"""Install a verified release from the pulled workspace into the live profile.

Runs inside the existing Codespace after `git pull`. It only stages the eight
release files and atomically repoints current-chat.py; chat SQLite, workspace
files and the live queue are never modified. The supervisor is started by the
workspace pilot-start.sh, whose server stays at HTTP 503 until port 8765 is
verified private.
"""
import argparse, contextlib, hashlib, os, re, shutil, sys, uuid
from pathlib import Path
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_switch as switch

BRANCH='hermes-lab-ad71824'
PROFILE=Path.home()/'.agent-cloud-pilot-v11'/'hermes-go-profile'

def load_bundle(source):
    """Read and verify the exact workspace release bundle without network."""
    source=Path(source)
    require=switch.require
    require(source.is_dir() and not source.is_symlink(),'workspace source')
    files={}
    for name in switch.FILES:
        path=source/name
        require(path.is_file() and not path.is_symlink(),'missing release file: '+name)
        data=path.read_text(encoding='utf-8')
        compile(data,name,'exec')
        files[name]=data
    manifest=''.join(hashlib.sha256(files[name].encode()).hexdigest()+'  '+name+'\n' for name in switch.FILES)
    sums=source/'SHA256SUMS'
    require(sums.is_file() and not sums.is_symlink() and sums.read_text(encoding='utf-8')==manifest,'workspace manifest mismatch')
    files['SHA256SUMS']=manifest
    return files,hashlib.sha256(manifest.encode()).hexdigest()

def lock(home):
    try:
        import fcntl
    except ImportError:
        return contextlib.nullcontext()
    @contextlib.contextmanager
    def held():
        with (Path(home)/'owner-update.lock').open('a') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield
    return held()

def deploy(source,home,ref):
    require=switch.require
    require(re.fullmatch('[a-f0-9]{40}',ref or ''),'full commit required')
    source=Path(source); home=Path(home)
    require(home.is_dir() and not home.is_symlink(),'profile directory')
    files,pin=load_bundle(source)
    with lock(home):
        new=switch.stage(home,ref,files,pin)
        link=home/'current-chat.py'
        old=link.resolve(strict=True) if link.is_symlink() else link if link.is_file() else None
        if old==new:return new
        if old is not None:
            saved=home/('before-'+ref+'.py')
            require(not saved.is_symlink() and not saved.exists(),'backup name already exists')
            if link.is_symlink():saved.symlink_to(old)
            else:shutil.copy2(link,saved)
        tmp=home/('.deploy-'+uuid.uuid4().hex)
        try:
            tmp.symlink_to(new)
            os.replace(tmp,link)
        finally:
            tmp.unlink(missing_ok=True)
    return new

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',default=str(Path(__file__).resolve().parent))
    parser.add_argument('--home',default=str(PROFILE))
    parser.add_argument('--ref',required=True)
    args=parser.parse_args()
    os.umask(0o077)
    try:
        new=deploy(args.source,args.home,args.ref)
        print('DEPLOYED '+args.ref+' '+str(new))
    except Exception as exc:
        print('DEPLOY FAILED: '+(str(exc) if type(exc)==RuntimeError else type(exc).__name__),file=sys.stderr)
        raise SystemExit(1)

if __name__=='__main__':main()
