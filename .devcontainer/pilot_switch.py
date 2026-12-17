"""Owner-only CLI, invoked over an authenticated session. Never imported by chat."""
import hashlib, http.client, json, os, re, signal, sqlite3, subprocess, sys, tempfile, time, uuid
from contextlib import closing
from pathlib import Path

if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_quota as quota

FILES=('pilot_chat.py','pilot_game.py','pilot_quota.py','pilot_media.py','pilot_video.py',
       'coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py')
OLD='99db11f3096ac52d6d2becd79b6a91f7fb4b9c7a524e7101bd687c930cc11e6a'
GUARD='87ea2db940bcb173f0928f0a1977eeb0bc09c25b445a1e77dc96ca77698e86f5'

def require(ok,reason):
    if not ok:raise RuntimeError(reason)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def stage(home,ref,data,pin):
    require(re.fullmatch('[a-f0-9]{40}',ref) and set(data)==set(FILES)|{'SHA256SUMS'},'bundle names')
    manifest=''.join(hashlib.sha256(data[f].encode()).hexdigest()+'  '+f+'\n' for f in FILES)
    require(manifest==data['SHA256SUMS'] and hashlib.sha256(manifest.encode()).hexdigest()==pin,'manifest')
    releases=home/'releases'
    releases.mkdir(exist_ok=True)
    require(not releases.is_symlink(),'release root')
    dst=releases/ref
    if not dst.exists():
        with tempfile.TemporaryDirectory(dir=releases) as tmp:
            sub=Path(tmp)/'candidate'
            sub.mkdir(mode=0o700)
            for f,source in data.items():
                if f in FILES:compile(source,f,'exec')
                (sub/f).write_bytes(source.encode())
                (sub/f).chmod(0o400)
            sub.rename(dst)
    require(not dst.is_symlink() and all(not (dst/f).is_symlink() and (dst/f).read_bytes()==v.encode() for f,v in data.items()),'existing release mismatch')
    return dst/'pilot_chat.py'

def idle(c):
    require(not c.execute("select 1 from jobs where state in ('queued','running') limit 1").fetchone(),'active queue')

def swap(home,old,new,stop):
    """Caller must hold deployment lock. Back up with a distinct read handle."""
    link=home/'current-chat.py'
    path=home/'pilot-chat.sqlite'
    require(link.is_symlink() and link.resolve(strict=True)==old and new.is_file() and not new.is_symlink(),'selection')
    require(path.is_file() and not path.is_symlink(),'database')
    backups=home/'backups'
    backups.mkdir(mode=0o700,exist_ok=True)
    require(not backups.is_symlink(),'backup directory')
    prefix='pre-'+new.parent.name+'-'+uuid.uuid4().hex
    target=backups/(prefix+'.sqlite')
    restore=home/(prefix+'.py')
    tmp=home/('.switch-'+uuid.uuid4().hex)
    with closing(sqlite3.connect(path,timeout=4)) as lock:
        lock.execute('begin immediate')
        idle(lock)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            require(dst.execute('pragma integrity_check').fetchall()==[('ok',)],'backup check')
        restore.symlink_to(old)
        tmp.symlink_to(new)
        try:
            require(link.resolve()==old,'changed selection')
            stop()
            os.replace(tmp,link)
        finally:
            tmp.unlink(missing_ok=True)
    return target

def preserved(home,snapshot):
    with closing(sqlite3.connect((home/'pilot-chat.sqlite').as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('attach database ? as prior',(snapshot.as_uri()+'?mode=ro',))
        require(c.execute('pragma main.quick_check').fetchall()==[('ok',)],'db check')
        for table in ('jobs','notes','pilot_resume','pilot_outputs','pilot_learning'):
            if c.execute("select 1 from prior.sqlite_master where type='table' and name=?",(table,)).fetchone():
                require(not c.execute(f'select * from prior.{table} except select * from main.{table} limit 1').fetchone(),'changed history')

def ready(source):
    conn=http.client.HTTPConnection('127.0.0.1',8765,timeout=3)
    try:
        conn.request('GET','/ready')
        res=conn.getresponse()
        return (res.status==200 and res.getheader('X-Hermes-Release')==source.parent.name
                and res.getheader('X-Hermes-SHA256')==digest(source) and res.read(16)==b'true')
    except OSError:return False
    finally:conn.close()

def private():
    require(os.environ.get('CODESPACE_NAME')==quota.SPACE,'wrong machine')
    raw=subprocess.check_output(['gh','codespace','ports','-c',quota.SPACE,'--json','sourcePort,visibility'],
        stderr=subprocess.DEVNULL,timeout=14,env={k:os.environ[k] for k in ('HOME','PATH','GH_TOKEN','GITHUB_TOKEN') if k in os.environ})
    require([r['visibility'] for r in json.loads(raw) if r['sourcePort']==8765]==['private'],'port visibility')

def processes(home):
    """Match the exact lock holder, script digest, child and loopback listener."""
    sockets={v[9] for row in Path('/proc/net/tcp').read_text().splitlines()[1:]
             if (v:=row.split())[1]=='0100007F:223D' and v[3]=='0A'}
    require(len(sockets)==1,'loopback listener')
    socket='socket:['+sockets.pop()+']'
    matches=[]
    for folder in Path('/proc').glob('[0-9]*'):
        try:
            if not (folder/'fd/9').samefile(home/'chat.lock') or folder.stat().st_uid!=os.getuid():continue
            args=(folder/'cmdline').read_bytes().decode().rstrip('\0').split('\0')
            if len(args)!=3 or Path(args[0]).name!='bash' or args[2]!='--guard':continue
            guard=Path(args[1])
            if guard.name!='pilot-start.sh' or not guard.is_absolute() or digest(guard)!=GUARD:continue
            for proc in Path('/proc').glob('[0-9]*'):
                child=proc.name
                try:
                    if not re.search(r'(?m)^PPid:\s*'+folder.name+r'$',(proc/'status').read_text()):continue
                except OSError:continue
                argv=(proc/'cmdline').read_bytes().decode().rstrip('\0').split('\0')
                if argv[1:]!=['-I',str(home/'current-chat.py')]:continue
                if any(os.readlink(fd)==socket for fd in (proc/'fd').iterdir()):
                    matches.append((int(folder.name),int(child),guard))
        except (OSError,UnicodeError):continue
    require(len(matches)==1,'supervisor identity')
    return matches[0]

def stop_verified(home,identity):
    import fcntl
    pidfd=os.pidfd_open(identity[0])
    try:
        require(processes(home)==identity,'process changed')
        signal.pidfd_send_signal(pidfd,signal.SIGTERM)
    finally:os.close(pidfd)
    with (home/'chat.lock').open() as handle:
        for _ in range(120):
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB);return
            except BlockingIOError:time.sleep(.1)
    raise RuntimeError('guard stop timeout')

def start(home,script,source):
    require(digest(script)==GUARD,'supervisor digest')
    subprocess.run(['bash',str(script)],cwd=home,check=True,timeout=10)
    for _ in range(60):
        if ready(source):return processes(home)
        time.sleep(.5)
    raise RuntimeError('readiness timeout')

def dependencies(home,old,new):
    python,=home.glob('installs/*/environments/*/venv/bin/python')
    for pkg in old.parent.iterdir():
        if not pkg.is_dir() or not pkg.is_symlink():continue
        dest=new.parent/pkg.name
        require(pkg.resolve(strict=True).is_relative_to(home.parent),'external dependency')
        if not dest.is_symlink():dest.symlink_to(pkg.resolve())
        require(dest.resolve()==pkg.resolve(),'changed dependency')
    code="""import sys
sys.path.insert(0,sys.argv[1])
import pilot_chat as p
p.check_bundle(p.SOURCE.parent)
import pilot_game, pilot_media, pilot_quota, pilot_video, coding_syntax, coding_wasi_host
import docx, openpyxl, pptx, PIL
from PIL import ImageFont
ImageFont.truetype('DejaVuSans.ttf',25)
sys.path.insert(0,str(p.S))
import importlib.util
if not importlib.util.find_spec('run_agent'):raise RuntimeError()
"""
    subprocess.run([str(python),'-I','-B','-c',code,str(new.parent)],env={'PATH':os.environ['PATH'],'HOME':str(home.parent.parent)},
                   check=True,timeout=30,capture_output=True)

def verify_previous(old):
    if old.parent.name=='c3ef3fe':
        require(digest(old)=='22b70effeae0bc7f7fa52637cf8e2989fea6ab1da6870919e6215085229f469f','unexpected current release')
        manifest=''
        for name in ('coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py','pilot_video.py'):
            file=old.parent/name
            require(not file.is_symlink() and file.is_file(),'missing rollback dependency')
            manifest+=digest(file)+'  '+name+'\n'
        require(hashlib.sha256(manifest.encode()).hexdigest()=='d4262c922710ce4a52375ecd00976327b4dc9249f441e5794be53b5212057bb3','rollback hash')
    elif old.parent.name=='bd59044':require(digest(old)==OLD,'old digest')
    else:
        require(re.fullmatch('[a-f0-9]{40}',old.parent.name) and (old.parent/'SHA256SUMS').is_file(),'unsupported baseline')
        require(all(digest(old.parent/n)+'  '+n in (old.parent/'SHA256SUMS').read_text().splitlines() for n in FILES),'baseline integrity')

def activate(home,ref,packet):
    private()
    old=(home/'current-chat.py').resolve(strict=True)
    require(old.parent.parent==home/'releases' and old.name=='pilot_chat.py','old path')
    verify_previous(old)
    require(all((old.parent/n).is_file() for n in FILES if n not in ('pilot_game.py','pilot_quota.py','pilot_media.py')),'rollback incomplete')
    require(ready(old),'old readiness')
    identity=processes(home)
    require(quota.permitted(),'metering')
    new=stage(home,ref,packet['files'],packet['pin'])
    require(old!=new,'already active')
    dependencies(home,old,new)
    private()
    require(ready(old) and quota.permitted(),'preflight changed')
    starting=False
    def stop():
        nonlocal starting
        starting=True
        stop_verified(home,identity)
    try:
        new.with_name('.pending').touch()
        backup=swap(home,old,new,stop)
        active=start(home,identity[2],new)
        preserved(home,backup)
        private()
        print('CANDIDATE '+digest(new),flush=True)
        import select
        require(select.select([sys.stdin],[],[],75)[0] and sys.stdin.readline().strip()=='entry '+ref,'external entry')
        require(ready(new) and processes(home)==active,'postcheck')
        require(quota.permitted(),'quota expired')
        new.with_name('.pending').unlink()
        print('ACTIVE '+ref,flush=True)
    except BaseException:
        if starting:
            rollback(home,identity[2],old,new)
        raise

def rollback(home,script,old,new):
    import fcntl
    link=home/'current-chat.py'
    current=link.resolve()
    require(current in (old,new),'unexpected selection')
    if current==new:
        if ready(new):
            pair=processes(home)
            swap(home,new,old,lambda:stop_verified(home,pair))
        else:
            with (home/'chat.lock').open() as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                swap(home,new,old,lambda:None)
    if not ready(old):start(home,script,old)
    require(ready(old),'rollback readiness')
    print('RESTORED '+old.parent.name,flush=True)

def main():
    import fcntl
    os.umask(0o077)
    home=quota.HOME
    private()
    require(home.is_dir() and not home.is_symlink(),'profile')
    with (home/'owner-update.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        packet=json.loads(sys.stdin.readline(2000000))
        quota.install_observation(home,packet['observation'])
        info=quota.status()
        print('METERS '+json.dumps(info),flush=True)
        if len(sys.argv)==3 and sys.argv[1]=='--activate':
            activate(home,sys.argv[2],packet)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('STOP '+(str(exc) if type(exc)==RuntimeError else type(exc).__name__),flush=True)
        sys.exit(1)
