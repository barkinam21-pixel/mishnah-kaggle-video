"""Real kernel test with synthetic pipe broker and pathname Unix server only."""
import ctypes, errno, json, os, pathlib, socket, subprocess, sys, tempfile, time
from coder7b_socket_guard import restrict

def denied(fn):
    try:
        obj=fn()
        if isinstance(obj,socket.socket):obj.close()
    except OSError as e:
        if e.errno!=errno.EPERM:raise
    else:raise AssertionError('Unexpected permitted syscall')

def probe(role):
    for family in (socket.AF_INET,socket.AF_INET6,socket.AF_NETLINK):
        denied(lambda:socket.socket(family,socket.SOCK_STREAM))
    libc=ctypes.CDLL(None,use_errno=True)
    assert libc.socket(socket.AF_INET,socket.SOCK_STREAM,0)==-1 and ctypes.get_errno()==errno.EPERM
    a,b=socket.socketpair()
    try:
        a.sendall(b'pair');assert b.recv(4)==b'pair'
        denied(lambda:a.connect('/tmp/nonexistent-guard-fixture.sock'))
        denied(lambda:a.sendmsg([b'fixture']))
        denied(lambda:a.recvmsg(1))
    finally:a.close();b.close()
    if role=='worker':denied(lambda:socket.socket(socket.AF_UNIX,socket.SOCK_STREAM))
    # A child exec cannot remove the parent's filter.
    if role=='worker':
        check="import socket,errno\ntry: socket.socket(socket.AF_INET,socket.SOCK_STREAM)\nexcept OSError as e: assert e.errno==errno.EPERM\nelse: raise AssertionError('child network enabled')"
        subprocess.run([sys.executable,'-I','-c',check],check=True,timeout=5)
    print('KERNEL_ROLE_DENIAL_PASS',role,flush=True,file=sys.stderr)

if len(sys.argv)>1 and sys.argv[1]=='worker':
    restrict('worker');probe('worker')
    print(json.dumps({'op':'fixture'}),flush=True)
    assert json.loads(sys.stdin.readline())=={'result':'synthetic-ok'}
    print('WORKER_PIPE_PASS',flush=True)
elif len(sys.argv)>1 and sys.argv[1]=='server':
    restrict('server');probe('server')
    path=sys.argv[2]
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.bind(path);os.chmod(path,0o600);s.listen(1);s.settimeout(10)
        print('SERVER_READY',flush=True)
        conn,_=s.accept()
        with conn:
            assert conn.recv(32)==b'fixture'
            conn.sendall(b'synthetic-ok')
else:
    assert os.getuid()!=0
    with tempfile.TemporaryDirectory() as d:
        path=str(pathlib.Path(d)/'model.sock')
        argv=[sys.executable,str(pathlib.Path(__file__).resolve())]
        env={'HOME':d,'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
        with subprocess.Popen(argv+['server',path],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,text=True) as server:
            with subprocess.Popen(argv+['worker'],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as worker:
                try:
                    assert server.stdout.readline().strip()=='SERVER_READY'
                    # Broker is outside filters; only this fixed synthetic operation is allowed.
                    assert json.loads(worker.stdout.readline())=={'op':'fixture'}
                    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                        client.settimeout(5);client.connect(path);client.sendall(b'fixture')
                        result=client.recv(32).decode()
                    worker.stdin.write(json.dumps({'result':result})+'\n');worker.stdin.flush()
                    assert worker.stdout.readline().strip()=='WORKER_PIPE_PASS'
                    assert worker.wait(timeout=5)==server.wait(timeout=5)==0
                    print('ROOTLESS_KERNEL_PIPE_BROKER_FIXTURE_PASS',flush=True)
                finally:
                    for proc in (worker,server):
                        if proc.poll() is None:proc.kill();proc.wait()
