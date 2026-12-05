"""Secret checks retain only rule/path/line/commit metadata, never secret values."""
import argparse,json,os,pathlib,re,subprocess,sys,tempfile

def main():
 p=argparse.ArgumentParser();p.add_argument('tool');a=p.parse_args();root=pathlib.Path(__file__).resolve().parents[2]
 config=root/'.github/security/gitleaks.toml'
 tracked=subprocess.check_output(['git','-C',str(root),'ls-files','-z']).decode().split('\0')
 if any(any(part in ['node_modules','.next']for part in pathlib.PurePosixPath(f).parts)for f in tracked if f):raise RuntimeError('Tracked dependencies/build output require separate review; not silently skipped')

 with tempfile.TemporaryDirectory(prefix='pmk-secret-check-')as tmp:
  ignore=pathlib.Path(tmp)/'empty.ignore';ignore.write_text('')
  flags=['--config',str(config),'--gitleaks-ignore-path',str(ignore),'--ignore-gitleaks-allow','--redact=100','--no-banner','--no-color','--log-level','error','--report-format','json','--report-path','-','--timeout','120','--max-archive-depth','2']
  def scan(command,data=None):
   r=subprocess.run([a.tool]+command+flags,input=data,capture_output=True,text=True,timeout=140)
   if r.returncode not in [0,1]:raise RuntimeError('Scanner failed; raw output omitted')
   try:findings=json.loads(r.stdout or'[]')
   except json.JSONDecodeError:raise RuntimeError('Scanner report unavailable; raw output omitted')from None
   if bool(findings)!=(r.returncode==1):raise RuntimeError('Inconsistent scanner result')
   return findings
  # Deliberately fake format; construction avoids storing a credential-shaped literal.
  sample='1000000000'+':'+'ZYXWVUTSRQPONMLKJIHGFEDCBA9876543210a'
  if not any(x['RuleID']=='pmk-telegram-bot-token'for x in scan(['stdin'],json.dumps({'token':sample}))):raise RuntimeError('Telegram positive control failed')
  current=scan(['dir',str(root)])
  event_path=os.environ.get('GITHUB_EVENT_PATH');base=None;event={}
  if event_path:
   event=json.loads(pathlib.Path(event_path).read_text(encoding='utf-8'));base=event.get('pull_request',{}).get('base',{}).get('sha')or event.get('before')
  if not base or base=='0'*40:
   if event.get('ref')=='refs/heads/'+event.get('repository',{}).get('default_branch',''):base=None
   elif event.get('repository',{}).get('default_branch'):
    branch=event['repository']['default_branch'];r=subprocess.run(['git','-C',str(root),'merge-base','HEAD','refs/remotes/origin/'+branch],capture_output=True,text=True)
    if r.returncode:raise RuntimeError('Cannot establish new-branch base; history not skipped')
    base=r.stdout.strip()
   else:base='local-last-commit'
  if base=='local-last-commit':history='-1 HEAD'
  elif base is None:history='--all'
  else:
   if not re.fullmatch('[a-fA-F0-9]{40}',base):raise RuntimeError('Invalid base revision')
   if subprocess.run(['git','-C',str(root),'cat-file','-e',base+'^{commit}'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:raise RuntimeError('Base commit unavailable; history not skipped')
   history=base+'..HEAD'
  changed=scan(['git',str(root),'--log-opts='+history+' --full-history --no-ext-diff --no-textconv'])
  findings=current+changed
  safe=[{'rule':f.get('RuleID'),'file':f.get('File'),'line':f.get('StartLine'),'commit':f.get('Commit')}for f in findings]
  print(json.dumps({'current_tree_findings':len(current),'changed_history_findings':len(changed),'positive_control':'passed','findings':safe},ensure_ascii=True))
  return 1 if findings else 0
if __name__=='__main__':
 try:sys.exit(main())
 except Exception:
  print('Secret scan failed; no credential values or raw scanner output disclosed',file=sys.stderr);sys.exit(2)
