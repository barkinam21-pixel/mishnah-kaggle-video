"""Owner-only CLI, invoked over an authenticated session. Never imported by chat."""
import contextlib, math, shutil
import hashlib, http.client, json, os, re, signal, sqlite3, subprocess, sys, tempfile, time, uuid
from contextlib import closing
from pathlib import Path

if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_quota as quota

FILES=('pilot_chat.py','pilot_game.py','pilot_quota.py','pilot_media.py','pilot_video.py',
       'coding_syntax.py','coding_wasi_host.py','coding_wasi_guest.py')
OLD='99db11f3096ac52d6d2becd79b6a91f7fb4b9c7a524e7101bd687c930cc11e6a'
# Accepted supervisor scripts: the live c3ef3fe guard and the fixed port-bootstrap guard.
GUARDS={'87ea2db940bcb173f0928f0a1977eeb0bc09c25b445a1e77dc96ca77698e86f5',
        '0394371ad6b10906fd4945f1a587e5c8bb877c07b8eca9567acdb141eaaa727d',
        'd63c540ed00c4dcef895a0e5520a5a130bf63eb4806bae86f543ba0ffcb982c3'}
GUARD='d63c540ed00c4dcef895a0e5520a5a130bf63eb4806bae86f543ba0ffcb982c3'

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
    require(not c.execute("select 1 from jobs where state is null or state not in ('done','paused','partial') limit 1").fetchone(),'active queue')

def file_inventory(root,copy_to=None,*,sizes=False):
    """Enumerate only regular chat files under exact UUID directories, without following links."""
    import stat
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_DIRECTORY
    result={}
    if copy_to is not None:copy_to.mkdir(mode=0o700)
    if not root.exists() and not root.is_symlink():return result
    require(root.is_dir() and not root.is_symlink(),'invalid workspace')
    with contextlib.ExitStack() as outer:
        base=os.open(root,flags)
        outer.callback(os.close,base)
        for chat in sorted(os.listdir(base)):
            require(re.fullmatch('[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}',chat)
                    and stat.S_ISDIR(os.stat(chat,dir_fd=base,follow_symlinks=False).st_mode),'unexpected chat directory')
            folder=os.open(chat,flags,dir_fd=base)
            try:
                if copy_to is not None:(copy_to/chat).mkdir(mode=0o700)
                for name in sorted(os.listdir(folder)):
                    require(re.fullmatch(r'[\w-][\w.-]{0,108}',name),'unexpected workspace entry')
                    info=os.stat(name,dir_fd=folder,follow_symlinks=False)
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
                            info.st_uid==os.getuid() and info.st_size<=16000000,'unsafe file')
                    key=chat+'/'+name
                    if sizes:
                        result[key]=info.st_size
                        continue
                    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW,dir_fd=folder),'rb') as source:
                        before=os.fstat(source.fileno())
                        require(os.path.samestat(info,before) and before.st_nlink==1,'file replaced')
                        data=source.read(16000001)
                        after=os.fstat(source.fileno())
                    require(len(data)==before.st_size==info.st_size and before.st_ctime_ns==after.st_ctime_ns,'file changed')
                    result[key]=hashlib.sha256(data).hexdigest()
                    if copy_to is not None:
                        target=copy_to/chat/name
                        with target.open('xb') as f:
                            os.fchmod(f.fileno(),0o600)
                            f.write(data)
                            f.flush()
                            os.fsync(f.fileno())
                        os.utime(target,ns=(info.st_atime_ns,info.st_mtime_ns))
                if copy_to is not None:sync_folder(copy_to/chat)
            finally:os.close(folder)
    if copy_to is not None:sync_folder(copy_to)
    return result

def sync_folder(folder):
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def check_receipts(c,inventory):
    if not c.execute("select 1 from sqlite_master where type='table' and name='pilot_outputs'").fetchone():return
    for chat,name,expected in c.execute('select j.chat,o.name,o.digest from pilot_outputs o left join jobs j on j.id=o.origin'):
        require(chat and inventory.get(chat+'/'+name)==expected and expected,'output missing or changed')

def pair_digest(snapshot,inventory):
    h=hashlib.sha256()
    with snapshot.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    h.update(json.dumps(inventory,sort_keys=True,separators=(',',':')).encode())
    return h.hexdigest()

def copy_db(source,target,*,frozen=False):
    with target.open('xb') as f:os.fchmod(f.fileno(),0o600)
    # A live source must include committed WAL pages. A sealed snapshot is
    # self-contained, so an unrelated sidecar cannot supply extra pages.
    uri=source.as_uri()+'?mode=ro'+('&immutable=1' if frozen else '')
    with closing(sqlite3.connect(uri,uri=True)) as src,closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        require(dst.execute('pragma integrity_check').fetchall()==[('ok',)],'backup check')

def restore_snapshot(snapshot,dest):
    """Restore to a new private data directory. Never overwrite an existing profile."""
    folder=snapshot.with_suffix('.files')
    seal=snapshot.with_suffix('.sha256')
    require(not dest.exists() and not dest.is_symlink(),'restore destination occupied')
    require(folder.is_dir() and not folder.is_symlink() and all(p.is_file() and not p.is_symlink()
            for p in (snapshot,seal)) and seal.stat().st_size==64,'incomplete snapshot')
    expected=seal.read_text()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        restored=Path(tmp)/'recovered'
        restored.mkdir(mode=0o700)
        inventory=file_inventory(folder,restored/'pilot-work')
        require(pair_digest(snapshot,inventory)==expected,'snapshot mismatch')
        output=restored/'pilot-chat.sqlite'
        copy_db(snapshot,output,frozen=True)
        with closing(sqlite3.connect(output.as_uri()+'?mode=ro',uri=True)) as db:
            idle(db)
            check_receipts(db,inventory)
        require(file_inventory(restored/'pilot-work')==inventory,'restored file mismatch')
        sync_folder(restored)
        # Reserve the name exclusively, including against another simultaneous restore.
        dest.mkdir(mode=0o700)
        try:restored.replace(dest)
        except BaseException:
            dest.rmdir()
            raise
        sync_folder(dest.parent)

def snapshot_data(home,c,target,allowance):
    work=home/'pilot-work'
    sizes=file_inventory(work,sizes=True)
    db_size=c.execute('pragma page_size').fetchone()[0]*c.execute('pragma page_count').fetchone()[0]
    # Include rehearsal, potential rollback, filesystem metadata and headroom.
    reserve=4*(db_size+sum(sizes.values())+len(sizes)*8192)+32*1024*1024
    require(shutil.disk_usage(home).free>reserve,'insufficient local backup space')
    if allowance is not None:
        report=allowance()
        balance=report.get('gb_month') if isinstance(report,dict) else None
        require(type(balance) in (float,int) and math.isfinite(balance) and balance*1e9>reserve,'storage reserve unknown or insufficient')
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        snap=Path(tmp)/target.name
        copy_db(home/'pilot-chat.sqlite',snap)
        inventory=file_inventory(work,snap.with_suffix('.files'))
        require(sizes==file_inventory(snap.with_suffix('.files'),sizes=True),'file inventory changed')
        check_receipts(c,inventory)
        with snap.with_suffix('.sha256').open('x') as f:
            os.fchmod(f.fileno(),0o600)
            f.write(pair_digest(snap,inventory))
            f.flush()
            os.fsync(f.fileno())
        restore_snapshot(snap,Path(tmp)/'trial')
        require(file_inventory(work)==inventory,'workspace changed during backup')
        for ext in ('.files','.sha256','.sqlite'):
            snap.with_suffix(ext).rename(target.with_suffix(ext))
        sync_folder(target.parent)
    return inventory

def swap(home,old,new,stop,*,allowance=None):
    """Caller must hold deployment lock. Back up with a distinct read handle."""
    link=home/'current-chat.py'
    path=home/'pilot-chat.sqlite'
    require(link.is_symlink() and link.resolve(strict=True)==old and new.is_file() and not new.is_symlink(),'selection')
    require(path.is_file() and not path.is_symlink(),'database')
    backups=home/'backups'
    backups.mkdir(mode=0o700,exist_ok=True)
    require(not backups.is_symlink() and backups.stat().st_uid==os.getuid() and not backups.stat().st_mode&0o077,'backup directory')
    prefix='pre-'+new.parent.name+'-'+uuid.uuid4().hex
    target=backups/(prefix+'.sqlite')
    restore=home/(prefix+'.py')
    tmp=home/('.switch-'+uuid.uuid4().hex)
    with closing(sqlite3.connect(path,timeout=4)) as lock:
        lock.execute('begin immediate')
        idle(lock)
        inventory=snapshot_data(home,lock,target,allowance)
        restore.symlink_to(old)
        tmp.symlink_to(new)
        try:
            require(link.resolve()==old,'changed selection')
            if allowance is not None:
                private()
                require(ready(old) and quota.permitted(),'eligibility expired during backup')
                require(file_inventory(home/'pilot-work')==inventory,'workspace changed before stop')
                require(quota.permitted(),'metering expired')
            stop()
            os.replace(tmp,link)
        finally:
            tmp.unlink(missing_ok=True)
    return target

def preserved(home,snapshot):
    files=file_inventory(snapshot.with_suffix('.files'))
    require(pair_digest(snapshot,files)==snapshot.with_suffix('.sha256').read_text(),'snapshot mismatch')
    current=file_inventory(home/'pilot-work')
    require(current==files,'changed files')
    with closing(sqlite3.connect((home/'pilot-chat.sqlite').as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('attach database ? as prior',(snapshot.as_uri()+'?mode=ro&immutable=1',))
        require(c.execute('pragma main.quick_check').fetchall()==[('ok',)],'db check')
        for table in ('jobs','notes','pilot_requests','pilot_resume','pilot_outputs','pilot_learning'):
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
    require(quota.private_port(raw),'port visibility')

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
            if guard.name!='pilot-start.sh' or not guard.is_absolute() or digest(guard) not in GUARDS:continue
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
    require(digest(script) in GUARDS,'supervisor digest')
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
        backup=swap(home,old,new,stop,allowance=lambda:quota.status().get('github'))
        active=start(home,identity[2],new)
        preserved(home,backup)
        private()
        print('CANDIDATE '+digest(new),flush=True)
        import select
        require(select.select([sys.stdin],[],[],75)[0] and sys.stdin.readline().strip()=='entry '+ref,'external entry')
        private()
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

def record_meters(home,observation):
    """Install one owner observation and return the recomputed meter status."""
    require(home.is_dir() and not home.is_symlink(),'profile')
    quota.install_observation(home,observation)
    return quota.status()

def main():
    import fcntl
    os.umask(0o077)
    home=quota.HOME
    private()
    require(home.is_dir() and not home.is_symlink(),'profile')
    with (home/'owner-update.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        packet=json.loads(sys.stdin.readline(2000000))
        info=record_meters(home,packet['observation'])
        print('METERS '+json.dumps(info),flush=True)
        if len(sys.argv)==3 and sys.argv[1]=='--activate':
            activate(home,sys.argv[2],packet)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('STOP '+(str(exc) if type(exc)==RuntimeError else type(exc).__name__),flush=True)
        sys.exit(1)
