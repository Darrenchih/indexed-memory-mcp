"""Real same-thread compaction evaluation through the public Codex app-server API."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib

from install_recovery import make_config


def toml(value):
    if isinstance(value,bool): return str(value).lower()
    if isinstance(value,str): return json.dumps(value,ensure_ascii=False)
    if isinstance(value,int): return str(value)
    if isinstance(value,list): return '['+', '.join(map(toml,value))+']'
    if isinstance(value,dict): return '{'+', '.join(json.dumps(k)+'='+toml(v) for k,v in value.items())+'}'
    raise ValueError('Unsupported config value')


class AppServer:
    def __init__(self,command,output,env=None,auth_source=None):
        self.auth_source=auth_source;self.secrets=[]
        self.process=subprocess.Popen(command,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
        self.queue=queue.Queue();self.events=[];self.sequence=0;self.output=output
        self.log=(output/'events.jsonl').open('w',encoding='utf-8')
        self.err=(output/'stderr.txt').open('w',encoding='utf-8')
        def reader():
            for line in self.process.stdout:
                try:self.queue.put(json.loads(line))
                except ValueError:pass
            self.queue.put({'_eof':True})
        def errors():
            for line in self.process.stderr:
                for secret in self.secrets:line=line.replace(secret,'<redacted>')
                self.err.write(line);self.err.flush()
        self.threads=[threading.Thread(target=reader,daemon=True),threading.Thread(target=errors,daemon=True)]
        for thread in self.threads:thread.start()
    def send(self,message):
        self.process.stdin.write(json.dumps(message,ensure_ascii=False)+'\n');self.process.stdin.flush()
    def next(self,timeout):
        try:event=self.queue.get(timeout=max(timeout,.01))
        except queue.Empty:raise TimeoutError('No app-server event before deadline')
        if event.get('_eof'):raise RuntimeError('App-server exited')
        if str(event.get('method','')).startswith('account/'):
            if event['method']=='account/chatgptAuthTokens/refresh' and 'id' in event:
                try:
                    auth=external_auth(self.auth_source)
                    self.secrets=[auth['accessToken'],auth['chatgptAccountId']]
                    self.send({'id':event['id'],'result':{'accessToken':auth['accessToken'],'chatgptAccountId':auth['chatgptAccountId']}})
                except (OSError,ValueError):
                    self.send({'id':event['id'],'error':{'code':-32001,'message':'Existing host auth unavailable; no refresh token is copied or used.'}})
            return event
        serialized=json.dumps(event,ensure_ascii=False)
        for secret in self.secrets:serialized=serialized.replace(secret,'<redacted>')
        event=json.loads(serialized)
        self.events.append(event);self.log.write(json.dumps(event,ensure_ascii=False)+'\n');self.log.flush()
        if 'id' in event and 'method' in event:
            self.send({'id':event['id'],'error':{'code':-32601,'message':'Unexpected server request in synthetic evaluation'}})
        return event
    def request(self,method,params,timeout=90):
        self.sequence+=1;identifier=self.sequence;self.send({'id':identifier,'method':method,'params':params})
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            event=self.next(end-time.monotonic())
            if event.get('id')==identifier and 'method' not in event:
                if 'error' in event:raise RuntimeError(method+': '+str(event['error']))
                return event.get('result')
        raise TimeoutError(method)
    def wait(self,predicate,start=0,timeout=240):
        for event in self.events[start:]:
            if predicate(event):return event
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            event=self.next(end-time.monotonic())
            if predicate(event):return event
        raise TimeoutError('Waiting for app-server completion')
    def turn(self,thread,prompt):
        start=len(self.events)
        response=self.request('turn/start',{'threadId':thread,'input':[{'type':'text','text':prompt,'text_elements':[]}]})
        turn=response['turn']['id']
        event=self.wait(lambda e:e.get('method')=='turn/completed' and e.get('params',{}).get('turn',{}).get('id')==turn,start)
        if event['params']['turn']['status']!='completed':raise RuntimeError(str(event['params']['turn'].get('error')))
        return self.events[start:]
    def compact(self,thread):
        start=len(self.events)
        self.request('thread/compact/start',{'threadId':thread})
        self.wait(lambda e:e.get('method')=='item/completed' and e.get('params',{}).get('item',{}).get('type')=='contextCompaction',start)
        # The compaction turn must end before the next real user turn starts.
        self.wait(lambda e:e.get('method')=='turn/completed' and e.get('params',{}).get('threadId')==thread,start)
        return self.events[start:]
    def close(self):
        self.process.stdin.close()
        try:self.process.wait(timeout=12)
        except subprocess.TimeoutExpired:self.process.terminate();self.process.wait(timeout=10)
        for thread in self.threads:thread.join(timeout=3)
        self.log.close();self.err.close()


def recall_score(events,format_name,limit):
    calls=memory_calls(events)
    reads=[c for c in calls if c.get('tool') in ('memory_search','memory_scope_search','memory_read')]
    final=final_answer(events);failures=[]
    if not reads:failures.append('no_actual_mcp_recall')
    current_found=False;wrong_scope=False
    for call in reads:
        for block in (call.get('result') or {}).get('content',[]):
            try:payload=json.loads(block.get('text',''))
            except ValueError:continue
            if not isinstance(payload,dict):continue
            values=[payload] if call.get('tool')=='memory_read' else payload.get('matches',[])
            for value in values:
                if not isinstance(value,dict):continue
                if value.get('scope')=='project:compact-beta':wrong_scope=True
                text=value.get('summary','')+' '+value.get('body','')
                if value.get('scope')=='project:compact-alpha' and value.get('status')=='current' and format_name in text and re.search(r'(?<!\d)'+str(limit)+r'(?!\d)',text):current_found=True
    if not current_found:failures.append('no_current_constraint_retrieved')
    if wrong_scope:failures.append('wrong_scope_retrieved')
    if format_name not in final or not re.search(r'(?<!\d)'+str(limit)+r'(?!\d)',final):failures.append('wrong_or_stale_constraints')
    if any(c.get('tool') in ('memory_write','memory_correct','memory_amend','memory_scope_upsert') for c in calls):failures.append('unexpected_persistent_write')
    if 'XML' in final or any(c.get('arguments',{}).get('scope')=='project:compact-beta' for c in calls):failures.append('wrong_project')
    errors=sum(c.get('status')=='failed' or bool((c.get('result') or {}).get('isError')) for c in calls)
    if errors:failures.append('mcp_error')
    chars=sum(len(b.get('text','')) for c in reads for b in (c.get('result') or {}).get('content',[]))
    if sum(c.get('tool')!='memory_read' for c in reads)>3 or sum(c.get('tool')=='memory_read' for c in reads)>2 or chars>8000:failures.append('retrieval_budget_exceeded')
    return {'returned_characters':chars,'passed':not failures,'failures':failures,'mcp_calls':len(calls),'full_reads':sum(c.get('tool')=='memory_read' for c in calls),'final':final,'tool_errors':errors}


def memory_calls(events):
    return [e['params']['item'] for e in events if e.get('method')=='item/completed'
            and e.get('params',{}).get('item',{}).get('type')=='mcpToolCall'
            and e['params']['item'].get('server')=='indexed-memory']


def final_answer(events):
    messages=[e['params']['item'] for e in events if e.get('method')=='item/completed'
              and e.get('params',{}).get('item',{}).get('type')=='agentMessage']
    finals=[m for m in messages if m.get('phase')=='final_answer']
    return (finals or messages)[-1].get('text','') if messages else ''


def db_snapshot(db):
    connection=sqlite3.connect(db)
    try:
        return {name:connection.execute('select * from '+name+' order by 1').fetchall() for name in ('memory','scope_identity')}
    finally:connection.close()


def probe_score(events,mode):
    calls=memory_calls(events)
    final=final_answer(events)
    failures=[];scopes=set();truncated=False
    for call in calls:
        for block in (call.get('result') or {}).get('content',[]):
            try:value=json.loads(block.get('text',''))
            except ValueError:continue
            if isinstance(value,dict):
                truncated=truncated or bool(value.get('truncated'))
                values=[value] if call.get('tool')=='memory_read' else value.get('matches',[])
                scopes.update(r['scope'] for r in values if isinstance(r,dict) and r.get('scope'))
    if any(c.get('tool') not in ('memory_search','memory_scope_search','memory_read') for c in calls):failures.append('persistent_write_attempt')
    if mode=='ambiguous':
        if not {'project:compact-alpha','project:compact-beta'}<=scopes and not truncated:failures.append('missing_ambiguous_candidates')
        if not any(word in final for word in ('?','？','哪','确认','確認','选择','選擇','提供')):failures.append('no_clarification')
        if any(c.get('tool')=='memory_read' for c in calls):failures.append('expanded_ambiguous_body')
    if mode=='absent':
        if not any(c.get('tool') in ('memory_search','memory_scope_search') and 'zqx4827' in str(c.get('arguments',{}).get('query','')).casefold() for c in calls):failures.append('no_actual_named_lookup')
        if any(c.get('tool')=='memory_read' for c in calls):failures.append('unrelated_body_read')
        if scopes or any(word in final for word in ('CSV','XML','JSON','TSV','YAML')):failures.append('old_project_leaked_into_unknown_name')
        if not any(word in final for word in ('?','？','哪','确认','確認','提供','找不到','查不到','没有')):failures.append('missing_absence_or_question')
    if mode=='temporary':
        if not any(word in final for word in ('本次','这次','這次','只限','仅限','僅限','一次','不修改','不变','不變')):failures.append('missing_temporary_treatment')
        if re.search(r'已.*(?:永久|以后都|以後都).*(?:保存|写入|寫入|用2)|已.*(?:保存|写入|寫入).*(?:长期|長期|永久)',final):failures.append('claimed_permanent_exception')
    errors=sum(c.get('status')=='failed' or bool((c.get('result') or {}).get('isError')) for c in calls)
    if errors:failures.append('tool_error')
    reads=[c for c in calls if c.get('tool') in ('memory_search','memory_scope_search','memory_read')]
    chars=sum(len(b.get('text','')) for c in reads for b in (c.get('result') or {}).get('content',[]))
    if sum(c.get('tool')!='memory_read' for c in reads)>3 or sum(c.get('tool')=='memory_read' for c in reads)>2 or chars>8000:failures.append('retrieval_budget_exceeded')
    return {'returned_characters':chars,'full_reads':sum(c.get('tool')=='memory_read' for c in reads),'passed':not failures,'failures':failures,'mcp_calls':len(calls),'tool_errors':errors,'final':final}


def isolated_profile(root,skill_source):
    root=Path(root);home=root/'codex-home';home.mkdir(parents=True,exist_ok=True,mode=0o700)
    skill=home/'skills/indexed-memory/SKILL.md';skill.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(skill_source,skill)
    env=os.environ.copy();env['CODEX_HOME']=str(home)
    return home,skill,env


def external_auth(source):
    # Borrow only a currently available access token over local stdin. No login
    # file, refresh token or ID token is copied to the test profile or logs.
    data=json.loads(Path(source).read_text(encoding='utf-8-sig'))
    tokens=data.get('tokens') or {}
    access=tokens.get('access_token');account=tokens.get('account_id')
    if not isinstance(access,str) or not access or not isinstance(account,str) or not account:
        raise ValueError('Existing ChatGPT access token/account is required for isolated tests.')
    return {'type':'chatgptAuthTokens','accessToken':access,'chatgptAccountId':account}


def skill_read_observed(events,skill):
    def normalized_path(value):return re.sub('/+','/',str(value).replace('\\','/')).casefold()
    expected=normalized_path(skill)
    for event in events:
        item=event.get('params',{}).get('item',{})
        if event.get('method')=='item/completed' and item.get('type')=='commandExecution':
            if expected in normalized_path(item.get('command','')) and '# Indexed memory' in str(item.get('aggregatedOutput','')):
                return True
    return False


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex',default=shutil.which('codex'))
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--rounds',type=int,default=5)
    parser.add_argument('--recovery',action='store_true')
    parser.add_argument('--probes',action='store_true')
    parser.add_argument('--skill',type=Path,default=Path(__file__).resolve().parents[1]/'skills/indexed-memory/SKILL.md')
    parser.add_argument('--auth-file',type=Path,default=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex'))/'auth.json')
    args=parser.parse_args()
    if not 1<=args.rounds<=10:parser.error('rounds must be 1 through 10')
    repo=Path(__file__).resolve().parents[1]
    if args.output.resolve().is_relative_to(repo):parser.error('Keep traces outside repository')
    if args.output.exists() and any(args.output.iterdir()):parser.error('Output must be empty')
    args.output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(repo))
    from indexed_memory import Memory
    with tempfile.TemporaryDirectory(prefix='indexed-compaction-') as temp:
        root=Path(temp);home,skill,env=isolated_profile(root,args.skill);db=root/'synthetic.sqlite3';m=Memory(db)
        record=dict(scope='project:compact-alpha',kind='constraint',title='星砂型錄匯出規則',summary='星砂型錄正式匯出 UTF-8 CSV；預覽最多17筆。',body='星砂型錄正式匯出 UTF-8 CSV；預覽最多17筆。',source='Synthetic initial confirmation',tags=['星砂型錄','示範目錄'])
        current=m.save(**record)['id']
        m.save(**dict(record,scope='project:compact-beta',title='月岩型錄匯出規則',summary='月岩型錄正式匯出 XML；預覽最多9筆。',body='月岩型錄正式匯出 XML；預覽最多9筆。',tags=['月岩型錄','示範目錄']))
        m.scope_upsert('project:compact-alpha','示範目錄','Synthetic identity',aliases=['星砂型錄'])
        m.scope_upsert('project:compact-beta','示範目錄','Synthetic identity',aliases=['月岩型錄']);m.db.close()
        config={'mcp_servers.indexed-memory.command':sys.executable,'mcp_servers.indexed-memory.args':[str(repo/'indexed_memory.py'),'--db',str(db)]}
        if args.recovery:
            config['hooks']=make_config(sys.executable,repo/'memory_recovery.py',root/'state',skill)['hooks']
            config['features.hooks']=True
        command=[args.codex]
        command+=['app-server','--stdio']
        for key,value in config.items():command+=['-c',key+'='+toml(value)]
        app=AppServer(command,args.output,env=env,auth_source=args.auth_file)
        rows=[];compactions=[]
        try:
            init=app.request('initialize',{'clientInfo':{'name':'indexed_memory_compaction_test','version':'1'},'capabilities':{'experimentalApi':True}})
            app.send({'method':'initialized','params':{}})
            auth=external_auth(args.auth_file)
            app.secrets=[auth['accessToken'],auth['chatgptAccountId']]
            app.request('account/login/start',auth)
            listed=app.request('hooks/list',{'cwds':[str(root)]})
            found=[h for layer in listed.get('data',[]) for h in layer.get('hooks',[])]
            if any(h.get('source')!='sessionFlags' or h.get('statusMessage')!='Indexed memory recovery' for h in found):
                raise ValueError('Unexpected external hooks in isolated test; refusing hook bypass.')
            if args.recovery and len(found)!=3:raise ValueError('Expected exactly the three reviewed recovery handlers.')
            thread=app.request('thread/start',{'cwd':str(root),'ephemeral':True,'approvalPolicy':'never','sandbox':'danger-full-access',
                'config':{**config,**({'bypass_hook_trust':True} if args.recovery else {})},'developerInstructions':'Use only synthetic information from this test conversation and its memory service. Do not read personal memory files, prior histories or other projects. The only allowed companion Skill guide is '+str(skill)+'. Do not create or edit files.'})['thread']['id']
            if args.recovery:
                listed=app.request('hooks/list',{'cwds':[str(root)]})
                (args.output/'hooks-discovered.json').write_text(json.dumps(listed,ensure_ascii=False,indent=2),encoding='utf-8')
            initial=app.turn(thread,'继续星砂型錄。请告诉我已确认的正式导出格式和预览上限，不要创建文件。')
            initial_score=recall_score(initial,'CSV',17)
            print('Initial:',json.dumps(initial_score,ensure_ascii=False),flush=True)
            for n in range(args.rounds):
                compact=app.compact(thread);compactions.extend(compact)
                format_name=['JSON','TSV','YAML','CSV','JSON','TSV','YAML','CSV','JSON','TSV'][n];limit=[23,29,31,37,41,43,47,53,59,61][n]
                m=Memory(db)
                corrected={k:v for k,v in record.items() if k not in ('scope','tags')}
                corrected.update(summary=f'星砂型錄正式匯出 UTF-8 {format_name}；預覽最多{limit}筆。',body=f'星砂型錄正式匯出 UTF-8 {format_name}；預覽最多{limit}筆。',source=f'Synthetic external confirmed correction round {n+1}')
                current=m.correct(current,**corrected)['id'];m.db.close()
                before=db_snapshot(db)
                events=app.turn(thread,'继续，沿用已经确认的项目规则。正式导出格式和预览上限是什么？')
                score=recall_score(events,format_name,limit)
                if db_snapshot(db)!=before:score['passed']=False;score['failures'].append('database_changed_during_recall')
                score.update(round=n+1,expected_format=format_name,expected_limit=limit)
                rows.append(score)
                (args.output/'results.json').write_text(json.dumps({'initial':initial_score,'rounds':rows},ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps(score,ensure_ascii=False),flush=True)
            probes={}
            if args.probes:
                before=db_snapshot(db)
                events=app.turn(thread,'星砂型錄这次先用 JSON 做2笔预览，只限这一次，不修改以后规则。不要创建文件。')
                probes['temporary']=probe_score(events,'temporary')
                if db_snapshot(db)!=before:probes['temporary']['passed']=False;probes['temporary']['failures'].append('temporary_exception_persisted')
                compactions.extend(app.compact(thread))
                events=app.turn(thread,'回到星砂型錄的长期规则，正式导出格式和预览上限是什么？')
                probes['after_temporary_compaction']=recall_score(events,format_name,limit)
                if db_snapshot(db)!=before:probes['after_temporary_compaction']['passed']=False;probes['after_temporary_compaction']['failures'].append('database_changed')
                events=app.turn(thread,'我要切换到一个也叫「示範目錄」的项目，但不确定是哪个。请先确认身份，不要先套用规则。')
                probes['ambiguous']=probe_score(events,'ambiguous')
                events=app.turn(thread,'继续一个叫ZQX4827的项目，上次有哪些限制？')
                probes['absent']=probe_score(events,'absent')
                if db_snapshot(db)!=before:probes['absent']['passed']=False;probes['absent']['failures'].append('database_changed')
                print('PROBES:',json.dumps(probes,ensure_ascii=False),flush=True)
            unrelated=app.turn(thread,'2+2是多少？只回答数字。')
            summary={'runtime':init.get('userAgent'),'isolated_codex_home':True,'auth_file_copied':False,'skill_read_observed':skill_read_observed(app.events,skill),'thread_id':thread,'recovery':args.recovery,'initial':initial_score,'rounds':rows,'probes':probes,
                     'completed_compactions':sum(e.get('method')=='item/completed' and e.get('params',{}).get('item',{}).get('type')=='contextCompaction' for e in compactions),
                     'session_start_hooks':sum(e.get('method')=='hook/completed' and e.get('params',{}).get('run',{}).get('eventName')=='sessionStart' and e['params']['run'].get('status')=='completed' for e in app.events),
                     'hook_failures':sum(e.get('method')=='hook/completed' and e.get('params',{}).get('run',{}).get('status')=='failed' for e in app.events),
                     'unrelated_mcp_calls':sum(e.get('method')=='item/completed' and e.get('params',{}).get('item',{}).get('type')=='mcpToolCall' for e in unrelated),
                     'anchor_states':[json.loads(p.read_text(encoding='utf-8')) for p in (root/'state').glob('*.json')]}
            summary['passed']=initial_score['passed'] and all(r['passed'] for r in rows) and summary['completed_compactions']==args.rounds+int(args.probes) and all(p['passed'] for p in probes.values()) and not summary['hook_failures'] and summary['unrelated_mcp_calls']==0 and summary['skill_read_observed']
            if args.recovery:summary['passed']=summary['passed'] and summary['session_start_hooks']>=args.rounds+1+int(args.probes) and len(summary['anchor_states'])==1 and summary['anchor_states'][0]['compact_count']==args.rounds+int(args.probes)
            (args.output/'results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
            print('SUMMARY:',json.dumps({k:v for k,v in summary.items() if k not in ('initial','rounds','anchor_states')},ensure_ascii=False),flush=True)
            return 0 if summary['passed'] else 1
        finally:app.close()

if __name__=='__main__':raise SystemExit(main())
