"""Separate opt-in phone supervisor. Old runtime/queue schema remain unchanged."""
import contextlib,fcntl,json,os,pathlib,secrets,shutil,socket,subprocess,sys,tempfile,threading,time,uuid
import coder7b_model,coder7b_snapshot,coding_tasks,local_cpu,pilot,mobile_queue,hermes_mobile_runtime as old
import hermes_local_gate,coder7b_promotion

HERE=pathlib.Path(__file__).resolve()
STAGE=pilot.DEFAULT_ROOT/'hermes-coder7b-stage'
QUEUE=old.QUEUE
MODEL=STAGE/'model'
INSTALL=STAGE/'install'
BACKUPS=STAGE/'backups'
PIN=old.PIN
SPACE='fluffy-disco-xr9x5v466q99h9qw'

def gates():
    if os.getuid()==0 or os.environ.get('CODESPACES')!='true' or os.environ.get('CODESPACE_NAME')!=SPACE:
        raise RuntimeError('Existing authorized Codespace only')
    for k in ('PILOT_ZERO_BUDGET_CONFIRMED','PILOT_PRIVATE_PORT_CONFIRMED','PILOT_CODER7B_CUTOVER_CONFIRMED'):
        if os.environ.get(k)!='1':raise RuntimeError('Current operator verification required: '+k)
    if not (QUEUE/'flexible.sqlite3').is_file():raise RuntimeError('Existing queue required')
    old.require_private_port()
    wasi=pathlib.Path(os.environ.get(coding_tasks.WASI_ROOT,''))
    if not wasi.is_absolute() or not wasi.is_dir():raise RuntimeError('Pinned WASI directory required')
    import coding_wasi_host
    for name,size,sha in (coding_wasi_host.GUEST,coding_wasi_host.WHEEL):
        path=wasi/name
        if not path.is_file() or path.stat().st_size!=size or local_cpu.digest(path)!=sha:raise RuntimeError('WASI pin mismatch')
    STAGE.mkdir(mode=0o700,parents=True,exist_ok=True)
    return wasi

def prepare():
    gates()
    subprocess.run(['sudo','-n','unshare','--net','--','true'],check=True,timeout=10)
    with (STAGE/'supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        _prepare()

def _prepare():
    coder7b_model.prepare(MODEL,local_cpu.ROOT/'llama.tar.gz')
    home=INSTALL/'install-home';profile=home/'.hermes';source=profile/'hermes-agent'
    if not home.exists():
        profile.mkdir(mode=0o700,parents=True)
        script=INSTALL/'install.sh'
        subprocess.run(['/usr/bin/curl','--disable','-fsSL','--proto','=https','--proto-redir','=https','--max-time','45','https://raw.githubusercontent.com/NousResearch/hermes-agent/'+PIN+'/scripts/install.sh','-o',str(script)],check=True,timeout=50)
        env={'PATH':os.environ['PATH'],'HOME':str(home),'HERMES_HOME':str(profile),'LANG':'C.UTF-8','CI':'1','GIT_TERMINAL_PROMPT':'0'}
        subprocess.run(['bash',str(script),'--commit',PIN,'--dir',str(source),'--hermes-home',str(profile),'--non-interactive','--skip-browser','--skip-computer-use'],env=env,check=True,timeout=650)
    source,launcher=old.installed(INSTALL)
    dotenv=profile/'.env'
    if dotenv.exists() and dotenv.read_bytes():
        if dotenv.read_bytes()!=(source/'.env.example').read_bytes():raise RuntimeError('Unexpected candidate credentials')
    dotenv.write_bytes(b'');dotenv.chmod(0o600)
    print('CODER7B_PREPARED_NOT_ACTIVATED',flush=True)


def resident_tree_kib():
    entries={}
    for path in pathlib.Path('/proc').glob('[0-9]*/status'):
        try:
            data=dict(line.split(':',1) for line in path.read_text().splitlines() if ':' in line)
            entries[int(path.parent.name)]=(int(data['PPid']),int(data.get('VmRSS','0 kB').split()[0]))
        except (OSError,KeyError,ValueError):continue
    owned={os.getpid()}
    while True:
        new=owned|{pid for pid,(parent,_) in entries.items() if parent in owned}
        if new==owned:return sum(entries.get(pid,(0,0))[1] for pid in owned)
        owned=new


def offline(install,model,queue,wasi,*,rootless=False):
    if not rootless:hermes_local_gate.require_network_gate(allow_guard=False)
    if os.environ.get('PILOT_OFFLINE_REQUIRED')!='1':raise RuntimeError('Missing offline gate')
    os.environ[coding_tasks.WASI_ROOT]=str(wasi)
    coding_tasks.preflight()
    source,launcher=old.installed(install)
    if rootless:
        profile=source.parent/'profiles'/('pilot-coder7b-'+uuid.uuid4().hex)
        profile.mkdir(mode=0o700,parents=True)
    else:
        profile=source.parent;home=profile.parent
        if (profile/'.env').read_bytes()!=b'':raise RuntimeError('Unexpected candidate credentials')
    marker=profile/'pilot-fresh-profile';config=profile/'config.yaml'
    if marker.exists():raise RuntimeError('Candidate worker profile in use or interrupted')
    previous=config.read_bytes() if config.exists() else None
    marker.touch(mode=0o600,exist_ok=False)
    module='pilot_coder7b_'+uuid.uuid4().hex;shim=source/(module+'.py')
    stop=threading.Event();peaks=[]
    def sample():
        while not stop.is_set():
            peaks.append(resident_tree_kib());stop.wait(.25)
    sampler=threading.Thread(target=sample,daemon=True);sampler.start()
    try:
        ipc_dir=tempfile.TemporaryDirectory(prefix='pc7-') if rootless else contextlib.nullcontext()
        with ipc_dir as ipc_path,tempfile.TemporaryDirectory(prefix='worker-',dir=install) as d:
            ipc=pathlib.Path(ipc_path) if rootless else None
            if rootless:
                home=pathlib.Path(d)/'home'
                home.mkdir(mode=0o700)
            shim.write_text("import pathlib,runpy,sys\np=pathlib.Path(sys.argv[1]).resolve()\nsys.path.insert(0,str(p.parent))\nsys.argv=[str(p),'child']\nrunpy.run_path(str(p),run_name='__main__')\n")
            env={'HOME':str(home),'HERMES_HOME':str(profile),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONNOUSERSITE':'1','PILOT_OFFLINE_REQUIRED':'1','PILOT_BOUNDED_CONTEXT':'8192','HF_HUB_OFFLINE':'1','PILOT_QUEUE':str(queue),coding_tasks.WASI_ROOT:str(wasi)}
            command=[str(launcher),'--run-module',module,str(HERE)]
            with coder7b_model.session(model,ipc=ipc) as token:
                if rootless:
                    from coder7b_pipe_broker import Broker, QUEUE_POST_LIMIT
                    broker=Broker(ipc/'pipe',ipc/'model.sock',token,post_limit=QUEUE_POST_LIMIT)
                    broker.start()
                    env['PILOT_CODER7B_PIPE']=str(broker.root)
                    command=[sys.executable,str(HERE.with_name('coder7b_socket_guard.py')),'worker',*command]
                result=subprocess.run(command,input=token,text=True,env=env,cwd=d,timeout=1080)
                if rootless:
                    print('CODER7B_BROKER_POSTS',broker.posts,flush=True)
                    if broker.error is not None:raise RuntimeError('Restricted broker rejected a request')
                result.check_returncode()
    finally:
        stop.set();sampler.join(timeout=2)
        peak=max(peaks+[resident_tree_kib()])
        print('CODER7B_COMBINED_PEAK_KIB',peak,flush=True)
        shim.unlink(missing_ok=True);marker.unlink(missing_ok=True)
        if rootless:shutil.rmtree(profile)
        elif previous is None:config.unlink(missing_ok=True)
        else:config.write_bytes(previous);config.chmod(0o600)
    if peak>7*1024**2:raise RuntimeError('Combined sampled RSS above limit')

def isolated_command(queue,wasi,*,rootless=False):
    if rootless:
        return ['/usr/bin/env','-i','PATH=/usr/bin:/bin','LANG=C.UTF-8','PILOT_OFFLINE_REQUIRED=1',
                '/usr/bin/timeout','--kill-after=10','1190','/usr/bin/python3',str(HERE),
                'offline-rootless',str(old.INSTALL),str(MODEL),str(queue),str(wasi)]
    subprocess.run(['sudo','-n','unshare','--net','--','true'],check=True,timeout=10)
    return ['sudo','-n','unshare','--net','--','/bin/bash','-c',
            'set -e; ip link set lo up; exec setpriv --reuid="$1" --regid="$2" --clear-groups --no-new-privs /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 PILOT_OFFLINE_REQUIRED=1 /usr/bin/timeout --kill-after=10 1190 /usr/bin/python3 "$3" offline "$4" "$5" "$6" "$7"',
            'sh',str(os.getuid()),str(os.getgid()),str(HERE),str(INSTALL),str(MODEL),str(queue),str(wasi)]


def trial(*,rootless=False):
    """Use the real mobile worker on a NEW synthetic queue; never consume the old one."""
    import acceptance,autonomous,live_flexible,workflow_state
    wasi=gates();coder7b_model.verify(MODEL);old.installed(old.INSTALL if rootless else INSTALL)
    transport='seccomp-pipe' if rootless else 'namespace'
    with (STAGE/'supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as reserve:
            reserve.bind(('127.0.0.1',8765));reserve.listen()
            root=STAGE/'trials'/uuid.uuid4().hex
            root.mkdir(mode=0o700,parents=True)
            queue=root/'queue'
            # Starting a fresh trial invalidates previous approval; retain evidence.
            receipt_path=STAGE/'trial-receipt.json'
            if receipt_path.exists():
                receipt_path.rename(root/'previous-trial-receipt.json')
            note='For summary output in note.txt use the exact prefix rows= before the count, followed by one LF.'
            db=live_flexible.open_queue(queue)
            try:
                workflow_state.remember(db,'cutover','summary',note,user_confirmed=True)
            finally:db.close()
            cases=[
                dict(input='   \n\t\n',note='?',expected_input='',expected_note='rows=0\n'),
                dict(input=' A \n B\n A\n\n',note='?',expected_input='A\nB\nA\n',expected_note='rows=3\n'),
                dict(input='  ים  \n\nא\n',note='?',expected_input='ים\nא\n',expected_note='rows=2\n')]
            db=live_flexible.open_queue(queue)
            try:
                    job=autonomous.submit(db,'In exactly ONE step create reusable main.py. Trim each line of fresh input.txt and discard blank lines. Keep the original order and every occurrence of repeated lines. Always open input.txt for writing, then write each retained line plus one LF. Write note.txt with the prefix from retrieved memory, the count of all retained occurrences and one LF. Export main.py, input.txt and note.txt.',
                    {'input.txt':' A \n\n b\nA\n','note.txt':'?'},'cutover',synthetic_confirmed=True,cases=cases)
            finally:db.close()
            log=root/'worker.log'
            with log.open('xb') as out:
                subprocess.run(isolated_command(queue,wasi,rootless=rootless),stdout=out,stderr=out,check=True,timeout=1210)
            lines=log.read_text(errors='replace').splitlines()
            peaks=[int(x.split()[-1]) for x in lines if x.startswith('CODER7B_COMBINED_PEAK_KIB ')]
            if len(peaks)!=1 or not 0<peaks[0]<=7*1024**2:raise RuntimeError('Combined peak gate failed')
            if rootless:
                posts=[int(x.split()[-1]) for x in lines if x.startswith('CODER7B_BROKER_POSTS ')]
                if len(posts)!=1 or posts[0]<2:raise RuntimeError('Multi-request broker acceptance missing')
            db=live_flexible.open_queue(queue)
            try:
                state=autonomous.status(db,job)
                if state['phase']!='complete' or len(state['steps'])!=1:raise RuntimeError('Isolated workflow did not complete')
                if not any(n['value']==note for n in state['context']):raise RuntimeError('Reopened memory not selected')
                if state['steps'][0]['receipt']['verification']!='user_cases_v1':raise RuntimeError('Independent acceptance missing')
                outputs=autonomous.completed_outputs(db,queue,job)
                if outputs.get('input.txt')!='A\nb\nA\n' or outputs.get('note.txt')!='rows=3\n':raise RuntimeError('Initial artifact mismatch')
                expected=acceptance.receipt(cases)
                task=state['steps'][0]['task']
                manifest=json.loads((queue/'file-runs'/task/'.manifest.json').read_text())
                if manifest.get('independent_acceptance')!=expected:raise RuntimeError('Receipt mismatch')
            finally:db.close()
            coder7b_promotion.write_receipt(receipt_path,SPACE,HERE.parent,job,expected,peaks[0],transport=transport)
            print('CODER7B_CUTOVER_TRIAL_PASS',job,flush=True)


def serve(*,rootless=False):
    wasi=gates();coder7b_model.verify(MODEL);old.installed(old.INSTALL if rootless else INSTALL)
    transport='seccomp-pipe' if rootless else 'namespace'
    command=isolated_command(QUEUE,wasi,rootless=rootless)
    with (STAGE/'supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        coder7b_promotion.require_receipt(STAGE/'trial-receipt.json',SPACE,HERE.parent,transport=transport)
        # Reserve the old dashboard port while snapshotting; active old server -> refuse,
        # never kill it. Worker lock held internally by snapshot.
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as reserve:
            reserve.bind(('127.0.0.1',8765));reserve.listen()
            backup=coder7b_snapshot.snapshot(QUEUE,BACKUPS)
        print('CODER7B_PRIVATE_BACKUP',backup.name,flush=True)
        host=os.environ['CODESPACE_NAME']+'-8765.'+os.environ['GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN']
        password=secrets.token_urlsafe(32)
        server=mobile_queue.Server(('127.0.0.1',8765),QUEUE,(host,'127.0.0.1:8765','localhost:8765'),access_check=old.require_private_port,auth_token=password)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        # Existing private log only; never commit this output or publish credentials.
        print('Private dashboard: https://'+host,flush=True)
        print('Dashboard login: pilot',flush=True)
        print('Dashboard session password:',password,flush=True)
        try:
            while True:
                old.require_private_port()
                if not old.pending_work(QUEUE):
                    time.sleep(2);continue
                # Stop on any failure; do not silently retry or switch models.
                subprocess.run(command,check=True,timeout=1210)
        finally:
            server.shutdown();server.server_close();thread.join(timeout=5)

if __name__=='__main__':
    os.umask(0o077)
    mode=sys.argv[1]
    if mode=='prepare':prepare()
    elif mode=='trial':trial()
    elif mode=='trial-rootless':trial(rootless=True)
    elif mode=='serve':serve()
    elif mode=='serve-rootless':serve(rootless=True)
    elif mode in ('offline','offline-rootless'):
        offline(*(pathlib.Path(x).resolve() for x in sys.argv[2:6]),rootless=mode=='offline-rootless')
    elif mode=='child':
        from coder7b_hermes_bridge import Coder7BPlanner
        token=sys.stdin.read()
        if len(token)!=64:raise RuntimeError('Invalid local token')
        broker=os.environ.get('PILOT_CODER7B_PIPE')
        planner=Coder7BPlanner(token,broker=broker) if broker else None
        result=mobile_queue.run_worker(pathlib.Path(os.environ['PILOT_QUEUE']),lambda:planner or Coder7BPlanner(token),1,900,coding_executor=coding_tasks.execute,stop_when_idle=True)
        if any(phase!='passed' for _,phase in result):raise RuntimeError('Worker task failed')
    else:raise SystemExit('prepare | trial | trial-rootless | serve | serve-rootless')
