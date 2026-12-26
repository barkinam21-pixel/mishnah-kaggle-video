"""Bounded owner-terminal renewal receiver (no network, no activation, no client routes).

Reads exactly one non-secret quota observation JSON from stdin, verifies the
exact GitHub workspace, Codespace, branch/ref and active release files, then
installs it through the verified pilot_switch/pilot_quota modules and prints
one METERS line inside nonce markers. It never accepts commands or tokens.
"""
import argparse, json, math, os, re, subprocess, sys, time
from pathlib import Path
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_quota as quota
import pilot_switch as switch

SPACE='fluffy-disco-xr9x5v466q99h9qw'
OWNER='barkinam21-pixel'
REPO='barkinam21-pixel/mishnah-kaggle-video'
BRANCH='hermes-lab-ad71824'
OBS_KEYS={'time','user','budget','workspace','control','state','report'}
MAX_INPUT=65536
MAX_AGE=90

def git(workspace,*args):
    return subprocess.check_output(['git','-C',str(workspace),*args],stderr=subprocess.DEVNULL,text=True,timeout=10).strip()

def verify_workspace(workspace,home,ref):
    require=switch.require
    workspace=Path(workspace).resolve();here=Path(__file__).resolve().parent
    require(here.parent==workspace and here.name=='.devcontainer','workspace path')
    require(os.environ.get('CODESPACE_NAME')==SPACE,'wrong Codespace')
    require(re.fullmatch('[a-f0-9]{40}',ref or ''),'full ref required')
    require(git(workspace,'rev-parse','HEAD')==ref,'workspace ref mismatch')
    require(git(workspace,'rev-parse','--abbrev-ref','HEAD')==BRANCH,'workspace branch mismatch')
    remote=git(workspace,'remote','get-url','origin')
    require(remote in ('https://github.com/'+REPO+'.git','https://github.com/'+REPO,
                       'git@github.com:'+REPO+'.git','git@github.com:'+REPO),'workspace repository mismatch')
    dirty=git(workspace,'status','--porcelain','--','.devcontainer/pilot_switch.py',
              '.devcontainer/pilot_quota.py','.devcontainer/pilot_renew.py')
    require(dirty=='','workspace helper modified')
    home=Path(home);link=home/'current-chat.py';active=home/'releases'/ref/'pilot_chat.py'
    require(link.is_symlink() and link.resolve(strict=True)==active,'active release ref mismatch')
    for name in switch.FILES:
        src=workspace/'.devcontainer'/name;dst=home/'releases'/ref/name
        require(src.is_file() and not src.is_symlink() and dst.is_file() and not dst.is_symlink()
                and src.read_bytes()==dst.read_bytes(),'current release file mismatch: '+name)
    require((workspace/'.devcontainer'/'SHA256SUMS').read_bytes()==(home/'releases'/ref/'SHA256SUMS').read_bytes(),
            'current release manifest mismatch')
    return home

def parse_observation(raw,now=None):
    require=switch.require
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_INPUT,'observation size')
    try:text=raw.decode('utf-8')
    except UnicodeDecodeError:raise RuntimeError('observation encoding')
    try:record=quota.strict_json(text)
    except Exception:raise RuntimeError('observation json')
    require(isinstance(record,dict) and set(record)==OBS_KEYS,'observation keys')
    require(record.get('user')==OWNER,'observation owner')
    t=record.get('time');now=time.time() if now is None else now
    require(type(t) in (int,float) and math.isfinite(t) and 0<=now-t<MAX_AGE,'stale observation')
    require(quota.budget_blocked(record.get('budget','')) and record.get('state')=='false'
            and record.get('control') in ('Use balance','Extra usage'),'budget or Go control unverified')
    require(isinstance(record.get('workspace'),str)
            and re.fullmatch(r'(wrk|org)_[A-Za-z0-9_-]{1,60}',record['workspace']),'workspace id')
    try:balance=quota.remaining(record.get('report'),quota.utc())
    except Exception:raise RuntimeError('allowance report invalid')
    require(all(math.isfinite(x) and x>0 for x in balance.values()),'free allowance empty')
    return record

def renew(workspace,home,ref,owner,repo,nonce,raw=None,now=None):
    require=switch.require
    require(owner==OWNER and repo==REPO,'identity mismatch')
    require(isinstance(nonce,str) and re.fullmatch('[0-9a-f]{16,64}',nonce),'nonce')
    home=verify_workspace(workspace,home,ref)
    record=parse_observation(raw,now)
    info=switch.record_meters(home,record)
    require(isinstance(info,dict) and 'eligible' in info,'meter status')
    return record,info

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workspace',required=True)
    parser.add_argument('--home',required=True)
    parser.add_argument('--ref',required=True)
    parser.add_argument('--owner',required=True)
    parser.add_argument('--repo',required=True)
    parser.add_argument('--nonce',required=True)
    args=parser.parse_args()
    try:
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        record,info=renew(args.workspace,args.home,args.ref,args.owner,args.repo,args.nonce,raw)
        print('HERMES_BEGIN '+args.nonce,flush=True)
        print('METERS '+json.dumps(info,separators=(',',':')),flush=True)
        print('HERMES_END '+args.nonce,flush=True)
    except Exception as exc:
        print('HERMES_RENEW_ERROR '+(str(exc) if type(exc)==RuntimeError else type(exc).__name__),
              file=sys.stderr,flush=True)
        raise SystemExit(1)

if __name__=='__main__':main()
