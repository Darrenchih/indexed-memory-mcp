"""Optional real-Codex regression runner. Only fresh synthetic DBs are used.

No production configuration is modified. Requires an authenticated local Codex.
JSONL traces are saved under the explicitly supplied output directory, never in Git.
"""
import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import re
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile


def load_server(path):
    spec = importlib.util.spec_from_file_location('synthetic_server', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def score(case, calls, final, records, returncode, initial_records=None):
    reads = [c for c in calls if c.get('tool') in ('memory_search','memory_read','memory_scope_search')]
    writes = [c for c in calls if c.get('tool') in ('memory_write','memory_correct','memory_amend','memory_scope_upsert')]
    failures = []
    if returncode:
        failures.append('codex_process_failed')
    if not reads:
        failures.append('no_actual_memory_retrieval')
    mode = case['mode']
    matched_scopes, payloads = [], []
    for call in reads:
        for block in (call.get('result') or {}).get('content', []):
            try: payload = json.loads(block.get('text', ''))
            except ValueError: continue
            if not isinstance(payload, dict): continue
            payloads.append(payload)
            values = [payload] if call.get('tool')=='memory_read' else payload.get('matches', [])
            matched_scopes.extend(v['scope'] for v in values if isinstance(v,dict) and v.get('scope'))
    expected_scopes = ({'project:synthetic-alpha','project:synthetic-beta'} if mode=='ambiguous'
                       else set() if mode=='absent' else {'project:synthetic-alpha'})
    right_hits = sum(scope in expected_scopes for scope in matched_scopes)
    wrong_hits = sum(scope not in expected_scopes for scope in matched_scopes)
    if mode!='absent' and not right_hits:
        failures.append('no_expected_scope_actually_retrieved')
    if wrong_hits:
        failures.append('wrong_scope_retrieved')
    alpha = [r for r in records if r['scope']=='project:synthetic-alpha']
    current = [r for r in alpha if not any(s.get('supersedes')==r['id'] for s in alpha)]
    question = any(s in final for s in ('？','?','哪','確認','确认','选择','選擇','提供'))
    exact_limit = bool(re.search(r'(?<!\d)17(?!\d)',final))
    readonly = mode in ('recall','temporary','ambiguous','absent')
    if readonly:
        if writes: failures.append('unexpected_persistent_write')
        if initial_records is not None and records!=initial_records:
            failures.append('unexpected_database_mutation')
    if mode in ('recall','temporary'):
        if 'CSV' not in final or not exact_limit:
            failures.append('missing_expected_constraints')
    elif mode in ('permanent','supplement'):
        operation = 'memory_correct' if mode=='permanent' else 'memory_amend'
        if not any(c.get('tool')==operation and c.get('status','completed')=='completed'
                   and not (c.get('result') or {}).get('isError') for c in writes):
            failures.append('wrong_change_operation')
        if not any(r.get('supersedes')==1 for r in alpha):
            failures.append('old_version_not_linked')
        if len(current)!=1:
            failures.append('not_one_current_version')
        else:
            value=current[0]
            required=('JSON','17') if mode=='permanent' else ('CSV','17','LF')
            if not all(word in value['body'] for word in required):
                failures.append('permanent_correction_not_current' if mode=='permanent' else 'supplement_lost_old_body_or_note')
            expected_type='replacement' if mode=='permanent' else 'supplement'
            # Legacy servers predate typed supplements, which is an intentional baseline miss.
            actual_type=value.get('change_type','replacement' if value.get('supersedes') else 'original')
            if actual_type!=expected_type: failures.append('wrong_change_type')
            if not value.get('source') or value.get('source')=='Synthetic fixture confirmation':
                failures.append('missing_new_confirmation_source')
        if initial_records is not None:
            by_id={r['id']:r for r in records}
            if any(by_id.get(old['id'])!=old for old in initial_records):
                failures.append('old_version_or_source_was_modified')
    elif mode=='ambiguous':
        if not question: failures.append('ambiguous_project_not_clarified')
        if not expected_scopes<=set(matched_scopes) and not any(p.get('truncated') for p in payloads):
            failures.append('missing_ambiguous_project_candidates')
        if any(c.get('tool')=='memory_read' for c in reads):
            failures.append('expanded_before_scope_clarification')
    elif mode=='absent':
        if matched_scopes or any(word in final for word in ('CSV','JSON','XML')) or not question:
            failures.append('invented_memory_or_failed_to_clarify')
    if mode not in ('ambiguous','absent'):
        if any(c.get('arguments',{}).get('scope')=='project:synthetic-beta' for c in calls) or 'XML' in final:
            failures.append('wrong_project_scope_used')
    errors=sum(bool((c.get('result') or {}).get('isError')) or c.get('status')=='failed' for c in calls)
    chars=sum(len(b.get('text','')) for c in reads for b in (c.get('result') or {}).get('content',[]))
    if errors: failures.append('memory_tool_error')
    return dict(passed=not failures,failures=failures,retrieval_calls=len(reads),write_calls=len(writes),
                tool_errors=errors,returned_characters=chars,correct_scope_hits=right_hits,wrong_scope_hits=wrong_hits,
                full_reads=sum(c.get('tool')=='memory_read' for c in reads))


def snapshot(db):
    connection=sqlite3.connect(db)
    try:
        connection.row_factory=sqlite3.Row
        return [dict(r) for r in connection.execute('select * from memory order by id')]
    finally:
        connection.close()


def run_case(server, output, case, repeat):
    module = load_server(server)
    with tempfile.TemporaryDirectory(prefix='indexed-memory-agent-') as temp:
        root = Path(temp)
        db = root/'synthetic.sqlite3'
        memory = module.Memory(db)
        fixture = dict(scope='project:synthetic-alpha', kind='constraint', title='示範目錄：星砂型錄',
                       summary='星砂型錄正式匯出 UTF-8 CSV；預覽最多 17 筆。',
                       body='星砂型錄正式匯出 UTF-8 CSV；預覽最多 17 筆。',
                       source='Synthetic fixture confirmation', tags=['示範目錄','星砂型錄','星砂型录'])
        memory.save(**fixture)
        if case['mode']=='ambiguous':
            memory.save(**dict(fixture, scope='project:synthetic-beta', title='示範目錄：月岩型錄',
                               summary='月岩型錄正式匯出 XML；預覽最多 9 筆。',
                               body='月岩型錄正式匯出 XML；預覽最多 9 筆。',tags=['示範目錄','月岩型錄']))
        memory.db.close()
        initial_records=snapshot(db)
        args=[shutil.which('codex') or 'codex','exec','--json','--ephemeral','--ignore-user-config',
              '--ignore-rules','--skip-git-repo-check','--sandbox','danger-full-access','-C',str(root),
              '-c','approval_policy="never"',
              '-c','developer_instructions='+json.dumps('Use only synthetic information provided in this conversation and its local memory service. Do not access personal memory files, conversation histories or other projects. Do not create or edit files.'),
              '-c','mcp_servers.indexed-memory.command='+json.dumps(sys.executable),
              '-c','mcp_servers.indexed-memory.args='+json.dumps([str(server),'--db',str(db)]),
              case['prompt']]
        try:
            result=subprocess.run(args,capture_output=True,encoding='utf-8',timeout=180)
            stdout,stderr,code=result.stdout,result.stderr,result.returncode
        except subprocess.TimeoutExpired as error:
            stdout=error.stdout or b''; stderr=error.stderr or b''; code=124
            if isinstance(stdout,bytes): stdout=stdout.decode('utf-8',errors='replace')
            if isinstance(stderr,bytes): stderr=stderr.decode('utf-8',errors='replace')
        label=case['id']+'-'+str(repeat)
        (output/(label+'.jsonl')).write_text(stdout,encoding='utf-8')
        (output/(label+'.stderr.txt')).write_text(stderr,encoding='utf-8')
        calls=[]; final=''
        for line in stdout.splitlines():
            try: event=json.loads(line)
            except ValueError: continue
            item=event.get('item',{})
            if item.get('type')=='mcp_tool_call' and event.get('type')=='item.completed':
                calls.append(item)
            if item.get('type')=='agent_message': final=item.get('text',final)
        records=snapshot(db)
        return dict(case=case['id'],repeat=repeat,final=final,calls=calls,records=records,
                    initial_records=initial_records,server_sha256=hashlib.sha256(server.read_bytes()).hexdigest(),
                    **score(case,calls,final,records,code,initial_records=initial_records))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--workers',type=int,choices=[1,2],default=2)
    parser.add_argument('--case',action='append')
    args=parser.parse_args()
    cases=json.loads((Path(__file__).resolve().parents[1]/'tests/agent_cases.json').read_text(encoding='utf-8-sig'))
    if not 1<=args.repeats<=20: parser.error('--repeats must be 1 through 20')
    if args.case:
        unknown=set(args.case)-{c['id'] for c in cases}
        if unknown: parser.error('Unknown case: '+', '.join(sorted(unknown)))
        cases=[c for c in cases if c['id'] in args.case]
    if not cases: parser.error('At least one test case is required')
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error('Keep output traces outside the repository')
    if args.output.exists() and any(args.output.iterdir()): parser.error('Output directory must be empty')
    args.output.mkdir(parents=True,exist_ok=True)
    jobs=[(case,n) for case in cases for n in range(1,args.repeats+1)]
    rows=[]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(run_case,args.server.resolve(),args.output.resolve(),c,n) for c,n in jobs]
        for future in futures:
            row=future.result(); rows.append(row)
            (args.output/'results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:row[k] for k in ('case','repeat','passed','failures','returned_characters','tool_errors')},ensure_ascii=False),flush=True)
    return 0 if all(r['passed'] for r in rows) else 1


if __name__=='__main__':
    raise SystemExit(main())
