"""Add reviewed recovery definitions without removing unrelated Codex hooks."""
import argparse
import base64
import copy
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import uuid

TAG='Indexed memory recovery'


def make_config(python,script,state,skill,windows=None):
    argv=[str(python),'-X','utf8',str(script),'--state-dir',str(state),'--skill',str(skill)]
    handler={'type':'command','command':shlex.join(argv),'timeout':10,'statusMessage':TAG,'additionalContextLimit':1000}
    if windows if windows is not None else os.name=='nt':
        quote=lambda v: "'"+str(v).replace("'","''")+"'"
        wrapped=("[Console]::InputEncoding=[System.Text.UTF8Encoding]::new($false); "
                 "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
                 "$OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
                 "$recoveryInput=[Console]::In.ReadToEnd(); $recoveryInput | & "+' '.join(map(quote,argv))+"; exit $LASTEXITCODE")
        encoded=base64.b64encode(wrapped.encode('utf-16-le')).decode('ascii')
        handler['commandWindows']='powershell.exe -NoProfile -NonInteractive -EncodedCommand '+encoded
    return {'hooks':{
        'SessionStart':[{'matcher':'^(startup|resume|compact)$','hooks':[copy.deepcopy(handler)]}],
        'UserPromptSubmit':[{'hooks':[copy.deepcopy(handler)]}],
        'PostToolUse':[{'matcher':r'^mcp__indexed[-_]memory__memory_.*$','hooks':[copy.deepcopy(handler)]}]}}


def merge(existing,addition):
    result=copy.deepcopy(existing)
    hooks=result.setdefault('hooks',{})
    if not isinstance(hooks,dict): raise ValueError('Existing hooks must be an object.')
    for event,groups in addition['hooks'].items():
        current=hooks.setdefault(event,[])
        if not isinstance(current,list): raise ValueError('Existing event hooks must be a list.')
        def owned(group):
            handlers=group.get('hooks',[]) if isinstance(group,dict) else []
            return bool(handlers) and all(isinstance(h,dict) and h.get('statusMessage')==TAG and
                                          'memory_recovery.py' in h.get('command','') for h in handlers)
        hooks[event]=[g for g in current if not owned(g)]+copy.deepcopy(groups)
    return result


def install(install_dir,skill,codex_home,state):
    install_dir=Path(install_dir).expanduser().resolve(); codex_home=Path(codex_home).expanduser().resolve()
    skill=Path(skill).expanduser().resolve(); state=Path(state).expanduser().resolve()
    if not skill.is_file(): raise ValueError('Install the companion Skill first.')
    script=install_dir/'memory_recovery.py'
    source=Path(__file__).resolve().parents[1]/'memory_recovery.py'
    install_dir.mkdir(parents=True,exist_ok=True); codex_home.mkdir(parents=True,exist_ok=True)
    if source.resolve()!=script.resolve(): shutil.copyfile(source,script)
    target=codex_home/'hooks.json'
    if target.is_symlink(): raise ValueError('Refusing to replace a hooks.json symlink.')
    existing=json.loads(target.read_text(encoding='utf-8-sig')) if target.exists() else {}
    if not isinstance(existing,dict): raise ValueError('Existing hooks file must be an object.')
    result=merge(existing,make_config(sys.executable,script,state,skill))
    changed=result!=existing; backup=None
    if changed:
        if target.exists():
            backup=codex_home/('hooks.indexed-memory-backup-'+uuid.uuid4().hex+'.json')
            shutil.copyfile(target,backup)
        temporary=target.with_name('hooks.indexed-memory-'+uuid.uuid4().hex+'.tmp')
        try:
            temporary.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            os.replace(temporary,target)
        finally: temporary.unlink(missing_ok=True)
    return {'installed':True,'changed':changed,'hooks_file':str(target),'script':str(script),'state_directory':str(state),
            'backup':str(backup) if backup else None,'trust':'Review this exact definition in Codex Hooks; trust is not modified by the installer.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install-dir',required=True,type=Path)
    parser.add_argument('--skill',required=True,type=Path)
    parser.add_argument('--codex-home',type=Path,default=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex')))
    parser.add_argument('--state-dir',required=True,type=Path)
    args=parser.parse_args()
    try: print(json.dumps(install(args.install_dir,args.skill,args.codex_home,args.state_dir),ensure_ascii=False))
    except (OSError,ValueError) as error:
        print(json.dumps({'installed':False,'error':str(error)},ensure_ascii=False),file=sys.stderr); return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
