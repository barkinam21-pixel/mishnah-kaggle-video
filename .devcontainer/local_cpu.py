"""Prepare and run a local model in the EXISTING Codespace, never on user PC."""
import argparse, fcntl, hashlib, json, os, pathlib, re, secrets, shutil, signal, subprocess, sys, tarfile, tempfile, time, urllib.request
import http.client
from contextlib import contextmanager
import pilot
import local_planner
import flex_dashboard

RELEASE="b12909"
ARCHIVE_URL="https://github.com/ggml-org/llama.cpp/releases/download/b12909/llama-b12909-bin-ubuntu-x64.tar.gz"
ARCHIVE_SHA="ccccd27421ff50287d7cccc4a6e333f519693cbe5077f2c6af333fc562b7457d"
ARCHIVE_SIZE=23668950
HF_REPO="bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF"
HF_FILE="Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
HF_API="https://huggingface.co/api/models/"+HF_REPO+"?blobs=true"
ROOT=pilot.DEFAULT_ROOT/"local-cpu-v19"
class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not newurl.startswith("https://"):raise ValueError("Non-HTTPS redirect refused")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),HTTPSRedirect())
def gates():
    if os.environ.get("CODESPACES")!="true" or os.getuid()==0 or os.uname().machine!="x86_64":raise SystemExit("Existing x64 non-root Codespace required")
    if os.environ.get("PILOT_ZERO_BUDGET_CONFIRMED")!="1" or os.environ.get("PILOT_PRIVATE_PORT_CONFIRMED")!="1":raise SystemExit("Confirm current zero spending budget, sufficient INCLUDED storage/compute and private dashboard port first")
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()
def fetch(url,dest,sha,size):
    if not re.fullmatch("[0-9a-f]{64}",sha) or type(size) is not int or not 0<size<=3_000_000_000:raise ValueError("Invalid download lock")
    if dest.is_file() and dest.stat().st_size==size and digest(dest)==sha:return
    if shutil.disk_usage(dest.parent).free<size+512*1024**2:raise RuntimeError("Insufficient disk")
    tmp=dest.with_suffix(dest.suffix+".part")
    try:
        h=hashlib.sha256();n=0;deadline=time.monotonic()+900
        with OPENER.open(url,timeout=30) as response,tmp.open("wb") as f:
            while True:
                b=response.read(1024*1024)
                if not b:break
                n+=len(b)
                if n>size or time.monotonic()>deadline:raise ValueError("Download limit")
                h.update(b);f.write(b)
        if n!=size or h.hexdigest()!=sha:raise ValueError("Download digest mismatch")
        os.replace(tmp,dest)
    finally:
        tmp.unlink(missing_ok=True)
def extract_verified_archive(tf,dest):
    """Use Python 3.12's data filter, with a traversal-safe 3.11 fallback."""
    try:
        tf.extractall(dest,filter="data")
        return
    except TypeError:
        pass
    root=pathlib.Path(dest).resolve()
    for member in tf.getmembers():
        target=(root/member.name).resolve()
        if not target.is_relative_to(root):raise RuntimeError("Archive path traversal refused")
    tf.extractall(dest)

def model_lock():
    # Exact immutable public metadata verified by V21's download and SHA256 check.
    data={"repo":HF_REPO,"file":HF_FILE,"revision":"ae44f08e1392f39c0e474af10c3ff8355c8b6688","sha256":"2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e","size":2497280736}
    lock=ROOT/"model-lock.json"
    if lock.exists():
        if json.loads(lock.read_text())!=data:raise ValueError("Cached lock differs from V21 verified model; inspect before replacing")
    else:
        tmp=lock.with_suffix(".tmp");tmp.write_text(json.dumps(data));os.replace(tmp,lock)
    return data
def prepare():
    lock=model_lock()
    print("MODEL_LOCK_VERIFIED",json.dumps(lock,sort_keys=True),flush=True)
    fetch("https://huggingface.co/"+HF_REPO+"/resolve/"+lock["revision"]+"/"+HF_FILE,ROOT/"model.gguf",lock["sha256"],lock["size"])
    print("MODEL_WEIGHT_SHA256_VERIFIED",flush=True)
    archive=ROOT/"llama.tar.gz";fetch(ARCHIVE_URL,archive,ARCHIVE_SHA,ARCHIVE_SIZE)
    print("LLAMA_RUNTIME_SHA256_VERIFIED",flush=True)
    dest=ROOT/"llama"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            stage=pathlib.Path(d)/"unpacked";stage.mkdir()
            with tarfile.open(archive,"r:gz") as tf:
                extract_verified_archive(tf,stage)
            if len(list(stage.rglob("llama-server")))!=1:raise RuntimeError("Server executable missing")
            os.replace(stage,dest)
    print("Pinned runtime and public GGUF prepared; no inference performed.",flush=True)
@contextmanager
def model_session(context=8192,cache="f16"):
    if (context,cache) not in ((8192,"f16"),(65536,"q4_0")):raise ValueError("Unsupported resource profile")
    model=ROOT/"model.gguf";lockfile=ROOT/"model-lock.json";archive=ROOT/"llama.tar.gz"
    if not lockfile.is_file() or not archive.is_file() or digest(archive)!=ARCHIVE_SHA:raise RuntimeError("Prepare and verify files first")
    lock=model_lock()
    if not model.is_file() or model.stat().st_size!=lock["size"] or digest(model)!=lock["sha256"]:raise RuntimeError("Model hash failed")
    # No external provider API or credentials are available to this subprocess.
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        base=pathlib.Path(d);token=secrets.token_hex(32);keyfile=base/"key";keyfile.write_text(token+"\n")
        # Load the executable from the verified archive, not a stale extracted directory.
        runtime=base/"runtime";runtime.mkdir()
        with tarfile.open(archive,"r:gz") as tf:extract_verified_archive(tf,runtime)
        binaries=list(runtime.rglob("llama-server"))
        if len(binaries)!=1 or not binaries[0].is_file():raise RuntimeError("Server executable missing")
        exe=binaries[0]
        env={"HOME":str(base),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","LD_LIBRARY_PATH":str(exe.parent),"HF_HUB_OFFLINE":"1"}
        p=subprocess.Popen([str(exe),"-m",str(model),"--alias",local_planner.MODEL,"--host","127.0.0.1","--port",str(local_planner.PORT),"--api-key-file",str(keyfile),"--no-webui","--no-context-shift","--ctx-size",str(context),"--parallel","1","--threads","2","--n-gpu-layers","0"]+(["--flash-attn","on","--cache-type-k",cache,"--cache-type-v",cache,"--ubatch-size","128"] if cache!="f16" else []),env=env,cwd=base,stdin=subprocess.DEVNULL)
        try:
            for _ in range(90):
                if p.poll() is not None:raise RuntimeError("Model server exited")
                c=http.client.HTTPConnection("127.0.0.1",local_planner.PORT,timeout=2)
                try:
                    c.request("GET","/health");r=c.getresponse();r.read(4096)
                    if r.status==200:break
                except OSError:pass
                finally:c.close()
                time.sleep(1)
            else:raise RuntimeError("Local model readiness timeout")
            catalog=verify_local_identity(token)
            actual=catalog["data"][0].get("meta",{}).get("n_ctx")
            if context==65536 and actual!=context:raise RuntimeError("64K served context not confirmed")
            print("MODEL_CONTEXT",actual,"requested",context,"cache",cache,flush=True)
            if p.poll() is not None:raise RuntimeError("Model process exited before authentication")
            print("LOCAL_MODEL_AUTHENTICATED_READY",flush=True)
            yield token,p
        finally:
            status=pathlib.Path(f"/proc/{p.pid}/status")
            if status.is_file():
                print("MODEL_MEMORY_CONTEXT",context," ".join(x.strip() for x in status.read_text().splitlines() if x.startswith(("VmRSS:","VmHWM:"))),flush=True)
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=10)
                except subprocess.TimeoutExpired:p.kill();p.wait()
def verify_local_identity(token):
    """Public health is not evidence of authenticated ownership."""
    def get(key):
        conn=http.client.HTTPConnection("127.0.0.1",local_planner.PORT,timeout=10)
        try:
            conn.request("GET","/v1/models",headers={"Authorization":"Bearer "+key})
            r=conn.getresponse()
            raw=r.read(128*1024+1)
            if len(raw)>128*1024:raise ValueError("Model list too large")
            return r.status,raw
        finally:conn.close()
    denied,_=get("invalid-"+secrets.token_hex(16))
    if denied not in (401,403):raise RuntimeError("Model endpoint does not reject wrong key")
    status,raw=get(token)
    if status!=200:raise RuntimeError("Authenticated model listing failed")
    catalog=json.loads(raw)
    models=catalog.get("data")
    if not isinstance(models,list) or {m.get("id") for m in models}!={local_planner.MODEL}:
        raise RuntimeError("Unexpected model identity")
    return catalog

def start():
    with model_session() as (token,p):
        host=f'{os.environ["CODESPACE_NAME"]}-8765.{os.environ["GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"]}'
        s=flex_dashboard.Server(("127.0.0.1",8765),pilot.DEFAULT_ROOT,(host,"127.0.0.1:8765","localhost:8765"),planner_factory=lambda:local_planner.LocalPlanner(token))
        print("Private dashboard: https://"+host,flush=True)
        try:s.serve_forever()
        finally:s.server_close()

def smoke():
    """Real Qwen inference through the production adapter, with independent output checks."""
    import file_tasks,live_flexible,flexible
    begin=time.monotonic()
    if os.environ.get("PILOT_OFFLINE_REQUIRED")=="1":
        import socket
        if {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Expected loopback-only network namespace")
        print("LOOPBACK_ONLY_NETWORK_NAMESPACE",flush=True)
    with model_session() as (token,p), tempfile.TemporaryDirectory(prefix="synthetic-smoke-",dir=ROOT) as d:
        root=pathlib.Path(d)
        db=live_flexible.open_queue(root)
        try:
            tid=file_tasks.submit(db,"Convert labels.txt to uppercase, and trim leading/trailing whitespace then lowercase note.txt. Preserve both file names.",{"labels.txt":"alpha Beta","note.txt":"  HELLO World  "})
            planner=local_planner.LocalPlanner(token)
            result=file_tasks.run(db,tid,planner.ask,root,"v20-live-smoke")
            print("V22_LIVE_RESULT",json.dumps({"phase":result["phase"],"history":result["history"],"model_calls":planner.calls,"phase_metrics":planner.metrics}),flush=True)
            if result["phase"]!="passed":raise RuntimeError("Live file task did not pass")
            expected={"labels.txt":"ALPHA BETA","note.txt":"hello world"}
            dest=root/"file-runs"/tid
            for name,value in expected.items():
                if (dest/name).read_text()!=value:raise RuntimeError("Independent expected output mismatch: "+name)
            db.close();db=live_flexible.open_queue(root)
            if flexible.status(db,tid)!=result:raise RuntimeError("Task persistence mismatch")
            print("V22_REAL_QWEN_FILE_TASK_PASS",flush=True)
            print("elapsed_seconds",round(time.monotonic()-begin,2),"model_calls",planner.calls,flush=True)
            status=pathlib.Path(f"/proc/{p.pid}/status")
            if status.is_file():
                print("MODEL_MEMORY", " ".join(x.strip() for x in status.read_text().splitlines() if x.startswith(("VmRSS:","VmHWM:"))),flush=True)
        finally:db.close()

def probe_64k():
    """Only after the bounded file smoke passes. A short decode at a 64K allocated context, not a 64K retrieval benchmark."""
    import socket,hermes_local_gate,text_tasks
    if {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("64K probe requires loopback-only network namespace")
    mem={row.split(":")[0]:int(row.split()[1])*1024 for row in pathlib.Path("/proc/meminfo").read_text().splitlines() if row.startswith(("MemTotal:","MemAvailable:"))}
    available=mem["MemAvailable"]
    cgroup=pathlib.Path("/sys/fs/cgroup/memory.max")
    if cgroup.is_file() and cgroup.read_text().strip()!="max":
        available=min(available,int(cgroup.read_text())-int(cgroup.with_name("memory.current").read_text()))
    print("RAM_AVAILABLE_BYTES",available,flush=True)
    if available<8*1024**3:
        print("V22_64K_SKIPPED_INSUFFICIENT_RAM",flush=True)
        return
    with model_session(65536,"q4_0") as (token,p):
        catalog=verify_local_identity(token)
        if hermes_local_gate.check_catalog(catalog)!=65536:raise RuntimeError("Wrong context")
        config=hermes_local_gate.config_candidate(catalog)
        assert config["model"]["context_length"]==65536 and config["fallback_providers"]==[]
        planner=local_planner.LocalPlanner(token)
        raw=planner.ask("implement",{"kind":"files","goal":"Remove leading and trailing whitespace from the text in sample.txt.","files":{"sample.txt":"  test  "}})
        changes=json.loads(raw)
        if set(changes)!={"sample.txt"} or text_tasks.apply(text_tasks.parse(json.dumps(changes["sample.txt"])),"  test  ")!="test":raise RuntimeError("64K short decode failed")
        print("V22_64K_Q4_SHORT_DECODE_PASS",json.dumps(planner.metrics),flush=True)
        print("HERMES_LOCAL_CONFIG_PREFLIGHT_ONLY_NO_HERMES_LAUNCH",flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=("prepare","serve","smoke"));args=ap.parse_args()
    gates()
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    with (pilot.DEFAULT_ROOT/"server-v19.lock").open("a") as exclusive:
        try:fcntl.flock(exclusive,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit("Another V19 session is active")
        if args.action=="prepare":prepare()
        elif args.action=="smoke":smoke()
        else:start()
