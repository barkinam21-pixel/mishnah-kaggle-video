"""Opt-in Coder 7B session; does not change the existing 4B lock."""
import os,pathlib,shutil,socket,subprocess,tarfile,tempfile,secrets,contextlib
import local_cpu,model_readiness,hermes_local_gate
MODEL='pilot-coder7b-trial'
SHA='509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c'
URL='https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf'
MAX_BYTES=4700000000

def verify(root):
    root=pathlib.Path(root)
    weights=root/'model.gguf'; archive=root/'llama.tar.gz'
    if not weights.is_file() or weights.is_symlink() or not 0<weights.stat().st_size<=MAX_BYTES or local_cpu.digest(weights)!=SHA:
        raise RuntimeError('Coder weights not verified')
    if not archive.is_file() or archive.is_symlink() or local_cpu.digest(archive)!=local_cpu.ARCHIVE_SHA:
        raise RuntimeError('Pinned llama runtime not verified')

def prepare(root,old_archive):
    root=pathlib.Path(root);root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not old_archive.is_file() or local_cpu.digest(old_archive)!=local_cpu.ARCHIVE_SHA:
        raise RuntimeError('Existing pinned runtime required; do not replace old install')
    archive=root/'llama.tar.gz'
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=root) as d:
            tmp=pathlib.Path(d)/'archive';shutil.copyfile(old_archive,tmp)
            if local_cpu.digest(tmp)!=local_cpu.ARCHIVE_SHA:raise RuntimeError('Copied runtime mismatch')
            os.replace(tmp,archive)
    weights=root/'model.gguf'
    if not weights.exists():
        if shutil.disk_usage(root).free<7*1024**3:raise RuntimeError('Insufficient storage headroom')
        with tempfile.TemporaryDirectory(dir=root) as d:
            tmp=pathlib.Path(d)/'model.gguf'
            subprocess.run(['/usr/bin/curl','--disable','-fLsS','--proto','=https','--proto-redir','=https','--max-time','240','--max-filesize',str(MAX_BYTES),URL,'-o',str(tmp)],
                           env={'HOME':d,'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},check=True,timeout=250)
            if not 0<tmp.stat().st_size<=MAX_BYTES or local_cpu.digest(tmp)!=SHA:raise RuntimeError('Model checksum mismatch')
            os.replace(tmp,weights)
    verify(root)

def available_memory():
    mem=int(next(x.split()[1] for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024
    limit=pathlib.Path('/sys/fs/cgroup/memory.max')
    if limit.is_file() and limit.read_text().strip()!='max':
        mem=min(mem,int(limit.read_text())-int(limit.with_name('memory.current').read_text()))
    return mem

@contextlib.contextmanager
def session(root,*,ipc=None):
    if ipc is None:
        hermes_local_gate.require_network_gate(allow_guard=False)
    if available_memory()<6*1024**3:raise RuntimeError('Insufficient memory for Coder and worker')
    verify(root)
    root=pathlib.Path(root)
    with tempfile.TemporaryDirectory(dir=root) as d:
        base=pathlib.Path(d);runtime=base/'runtime';runtime.mkdir()
        with tarfile.open(root/'llama.tar.gz','r:gz') as t:local_cpu.extract_verified_archive(t,runtime)
        exe,=list(runtime.rglob('llama-server'))
        token=secrets.token_hex(32);key=base/'key';key.write_text(token+'\n');key.chmod(0o600)
        env={'HOME':d,'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','LD_LIBRARY_PATH':str(exe.parent),'HF_HUB_OFFLINE':'1'}
        prefix=[]
        listen=['--host','127.0.0.1','--port','8081']
        get=None
        if ipc is None:
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex(('127.0.0.1',8081))==0:raise RuntimeError('Occupied model port')
        else:
            from coder7b_pipe_broker import local_request
            sock=ipc/'model.sock'
            prefix=[os.sys.executable,str(pathlib.Path(__file__).with_name('coder7b_socket_guard.py')),'server']
            listen=['--host',str(sock)]
            def get(_port,auth,timeout):
                status,_,body=local_request(sock,auth,'GET','/v1/models',timeout=timeout)
                return status,body
        with (base/'server.log').open('wb') as log:
            p=subprocess.Popen([*prefix,str(exe),'-m',str(root/'model.gguf'),'--alias',MODEL,*listen,'--api-key-file',str(key),'--no-webui','--no-context-shift','--ctx-size','8192','--parallel','1','--threads','2','--n-gpu-layers','0','--no-repack','--flash-attn','on','--cache-type-k','f16','--cache-type-v','f16','--batch-size','128','--ubatch-size','64'],env=env,cwd=base,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            def peak():
                status=pathlib.Path(f'/proc/{p.pid}/status').read_text().splitlines()
                return int(next(x.split()[1] for x in status if x.startswith('VmHWM:')))
            try:
                catalog=model_readiness.verify(token,MODEL,8081,timeout=120,process=p,get=get)
                if ipc is not None:
                    status=pathlib.Path(f'/proc/{p.pid}/status').read_text().splitlines()
                    if not sock.is_socket() or 'Seccomp:\t2' not in status or 'NoNewPrivs:\t1' not in status:
                        raise RuntimeError('Model kernel filter not active')
                if catalog['data'][0].get('meta',{}).get('n_ctx')!=8192 or peak()>6*1024**2:
                    raise RuntimeError('Model context or readiness memory gate')
                yield token
                if p.poll() is not None or peak()>6*1024**2:raise RuntimeError('Model process or memory gate failed')
                print('CODER7B_MODEL_PEAK_KIB',peak(),flush=True)
            finally:
                if p.poll() is None:
                    p.terminate()
                    try:p.wait(timeout=10)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
