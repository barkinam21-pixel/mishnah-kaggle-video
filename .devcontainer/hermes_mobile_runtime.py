"""Use the same pinned Hermes runtime with an independent loopback-only worker."""
import json,os,pathlib,shutil,socket,subprocess,sys,tempfile,threading,time,uuid
import coding_tasks,local_cpu,pilot,mobile_queue,hermes_local_gate

PIN="1c995639c17da957365945abb9967d30c7cc0cca"
HERE=pathlib.Path(__file__).resolve()
INSTALL=pilot.DEFAULT_ROOT/"hermes-v27"
QUEUE=pilot.DEFAULT_ROOT/"mobile-v27"

def installed(root):
    source=root/"install-home/.hermes/hermes-agent"
    launcher=source/".hermes/bin/hermes"
    if not launcher.is_file() or not os.access(launcher,os.X_OK):raise RuntimeError("Pinned Hermes launcher missing")
    if subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()!=PIN:raise RuntimeError("Hermes pin mismatch")
    return source,launcher

def offline(root,model,queue,limit,seconds,wasi_root=None):
    guard=os.environ.get("PILOT_LOOPBACK_GUARD_REQUIRED")=="1"
    hermes_local_gate.require_network_gate(allow_guard=guard)
    if os.environ.get("PILOT_OFFLINE_REQUIRED")!="1":raise RuntimeError("Offline gate missing")
    if wasi_root is not None:
        os.environ[coding_tasks.WASI_ROOT]=wasi_root
    coding_tasks.preflight()
    print("V29_CODING_BACKEND","wasi" if coding_tasks.WASI_ROOT in os.environ else "bubblewrap",flush=True)
    source,launcher=installed(root)
    local_cpu.ROOT=model
    install_home=source.parent
    with local_cpu.model_session(8192,"f16") as (token,_), tempfile.TemporaryDirectory(prefix="worker-",dir=root) as d:
        work=pathlib.Path(d);home=work/"home";home.mkdir(mode=0o700)
        profile=install_home/"profiles"/work.name;profile.mkdir(mode=0o700,parents=True)
        (profile/"pilot-fresh-profile").touch(mode=0o600)
        (profile/"config.yaml").write_text(json.dumps({"model":{"provider":"custom","default":"pilot-qwen-local","base_url":"http://127.0.0.1:8081/v1","context_length":8192},"fallback_providers":[],"mcp_servers":{},"memory":{"enabled":False}}))
        module="pilot_v27_"+uuid.uuid4().hex
        shim=source/(module+".py")
        shim.write_text("import pathlib,runpy,sys\np=pathlib.Path(sys.argv[1]).resolve()\nsys.path.insert(0,str(p.parent))\nsys.argv=[str(p),'child']\nrunpy.run_path(str(p),run_name='__main__')\n")
        env={"HOME":str(home),"HERMES_HOME":str(profile),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONNOUSERSITE":"1","PILOT_OFFLINE_REQUIRED":"1","PILOT_BOUNDED_CONTEXT":"8192","HF_HUB_OFFLINE":"1","PILOT_QUEUE":str(queue),"PILOT_LIMIT":str(limit),"PILOT_SECONDS":str(seconds)}
        if wasi_root is not None:
            env[coding_tasks.WASI_ROOT]=wasi_root
        if guard:
            env["LD_PRELOAD"]=os.environ["LD_PRELOAD"]
            env["PILOT_LOOPBACK_GUARD_REQUIRED"]="1"
        try:
            rt=json.loads(subprocess.check_output([str(launcher),"--print-runtime-command"],env=env,cwd=work,text=True,timeout=30))
            if not isinstance(rt,list) or not rt or not pathlib.Path(rt[0]).resolve().is_relative_to(install_home.resolve()):raise RuntimeError("Unexpected PM runtime")
            subprocess.run([str(launcher),"--run-module",module,str(HERE)],input=token,text=True,env=env,cwd=work,check=True,timeout=seconds+180)
        finally:shim.unlink(missing_ok=True);shutil.rmtree(profile)

def isolated_command(root,model,queue,limit,seconds):
    if os.getuid()==0:raise RuntimeError("Non-root launcher required")
    wasi_args=[os.environ[coding_tasks.WASI_ROOT]] if coding_tasks.WASI_ROOT in os.environ else []
    base=["/usr/bin/timeout","--kill-after=10","900","/usr/bin/python3",str(HERE),"offline",str(root),str(model),str(queue),str(limit),str(seconds),*wasi_args]
    probe=subprocess.run(["sudo","-n","unshare","--net","--","true"],capture_output=True,timeout=10)
    if probe.returncode==0:
        return ["sudo","-n","unshare","--net","--","/bin/bash","-c",'set -e; ip link set lo up; exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 PILOT_OFFLINE_REQUIRED=1 /usr/bin/timeout --kill-after=10 900 /usr/bin/python3 "$3" offline "$4" "$5" "$6" "$7" "$8" "${@:9}"','_',str(os.getuid()),str(os.getgid()),str(HERE),str(root),str(model),str(queue),str(limit),str(seconds),*wasi_args]
    guard=INSTALL/"loopback_guard.so"
    if not guard.is_file():raise RuntimeError("Loopback guard is not prepared")
    return ["setpriv","--no-new-privs","/usr/bin/env","-i","PATH=/usr/bin:/bin","LANG=C.UTF-8","PILOT_OFFLINE_REQUIRED=1","PILOT_LOOPBACK_GUARD_REQUIRED=1","LD_PRELOAD="+str(guard),*base]

def prepare():
    local_cpu.gates()
    local_cpu.prepare()
    root=INSTALL;home=root/"install-home";root.mkdir(mode=0o700,parents=True,exist_ok=True)
    source=HERE.with_name("loopback_guard.c");guard=root/"loopback_guard.so";tmp=guard.with_suffix(".tmp")
    subprocess.run(["cc","-shared","-fPIC","-O2","-Wall","-Werror","-o",str(tmp),str(source),"-ldl"],check=True,timeout=60)
    os.replace(tmp,guard)
    if (root/"install-home").exists():
        installed(root)
        return
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
    h=home/".hermes";h.mkdir(mode=0o700)
    script=root/"install.sh"
    subprocess.run(["curl","-fsSL","--max-time","45","https://raw.githubusercontent.com/nousresearch/hermes-agent/"+PIN+"/scripts/install.sh","-o",str(script)],check=True,timeout=50)
    env={"PATH":os.environ["PATH"],"HOME":str(home),"LANG":"C.UTF-8","CI":"1","GIT_TERMINAL_PROMPT":"0","HERMES_HOME":str(h)}
    subprocess.run(["bash",str(script),"--commit",PIN,"--dir",str(h/"hermes-agent"),"--hermes-home",str(h),"--non-interactive","--skip-browser","--skip-computer-use"],env=env,check=True,timeout=650)
    installed(root)

def serve():
    local_cpu.gates()
    installed(INSTALL)
    host=os.environ["CODESPACE_NAME"]+"-8765."+os.environ["GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"]
    server=mobile_queue.Server(("127.0.0.1",8765),QUEUE,(host,"127.0.0.1:8765","localhost:8765"))
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    print("Private dashboard: https://"+host,flush=True)
    try:
        while True:
            try:
                result=subprocess.run(isolated_command(INSTALL,local_cpu.ROOT,QUEUE,5,600),check=False,timeout=920)
                print("V29_WORKER_EXIT",result.returncode,flush=True)
            except subprocess.TimeoutExpired:
                print("V29_WORKER_TIMEOUT_RESTART",flush=True)
            time.sleep(2)
    finally:server.shutdown();server.server_close();t.join(timeout=5)

if __name__=="__main__":
    os.umask(0o077)
    mode=sys.argv[1]
    if mode=="child":
        from hermes_task_bridge import HermesPlanner
        token=sys.stdin.read()
        if len(token)!=64:raise RuntimeError("Invalid ephemeral token")
        result=mobile_queue.run_worker(pathlib.Path(os.environ["PILOT_QUEUE"]),lambda:HermesPlanner(token),int(os.environ["PILOT_LIMIT"]),int(os.environ["PILOT_SECONDS"]),coding_executor=coding_tasks.execute)
        if any(phase!="passed" for _,phase in result):raise RuntimeError("Worker task failed")
    elif mode=="offline":
        offline(*(pathlib.Path(x).resolve() for x in sys.argv[2:5]),int(sys.argv[5]),int(sys.argv[6]),*(sys.argv[7:8]))
    elif mode=="smoke":
        from test_v27_mobile import exercise
        root=pathlib.Path(sys.argv[2]).resolve() if len(sys.argv)>2 else pilot.DEFAULT_ROOT/"v29-smoke"
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        exercise(root/"queue",lambda queue:subprocess.run(isolated_command(INSTALL,local_cpu.ROOT,queue,1,420),check=True,timeout=650))
        print("V27_NATIVE_HERMES_MOBILE_HTTP_PASS",flush=True)
    elif mode=="prepare":prepare()
    elif mode=="serve":serve()
    else:raise SystemExit("prepare | serve | smoke | offline")
