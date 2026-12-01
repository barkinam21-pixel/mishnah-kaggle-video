"""Prepare and run a local model in the EXISTING Codespace, never on user PC."""
import argparse, fcntl, hashlib, json, os, pathlib, re, secrets, shutil, signal, subprocess, sys, tarfile, tempfile, time, urllib.request
import http.client
import pilot
import local_planner
import flex_dashboard

RELEASE="b12909"
ARCHIVE_URL="https://github.com/ggml-org/llama.cpp/releases/download/b12909/llama-b12909-bin-ubuntu-x64.tar.gz"
ARCHIVE_SHA="ccccd27421ff50287d7cccc4a6e333f519693cbe5077f2c6af333fc562b7457d"
ARCHIVE_SIZE=23668950
HF_REPO="bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF"
HF_FILE="Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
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
def model_lock():
    lock=ROOT/"model-lock.json"
    if lock.exists():data=json.loads(lock.read_text())
    else:
        with OPENER.open(HF_API,timeout=30) as response:
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Metadata size")
        meta=json.loads(raw)
        row=next(x for x in meta["siblings"] if x["rfilename"]==HF_FILE)
        data={"revision":meta["sha"],"sha256":row["lfs"]["sha256"],"size":row["size"]}
    if not re.fullmatch("[0-9a-f]{40}",data["revision"]) or not re.fullmatch("[0-9a-f]{64}",data["sha256"]) or type(data["size"]) is not int or not 2_000_000_000<=data["size"]<=3_000_000_000:raise ValueError("Model metadata invalid")
    if not lock.exists():
        tmp=lock.with_suffix(".tmp");tmp.write_text(json.dumps(data));os.replace(tmp,lock)
    return data
def prepare():
    lock=model_lock()
    fetch("https://huggingface.co/"+HF_REPO+"/resolve/"+lock["revision"]+"/"+HF_FILE,ROOT/"model.gguf",lock["sha256"],lock["size"])
    archive=ROOT/"llama.tar.gz";fetch(ARCHIVE_URL,archive,ARCHIVE_SHA,ARCHIVE_SIZE)
    dest=ROOT/"llama"
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            stage=pathlib.Path(d)/"unpacked";stage.mkdir()
            with tarfile.open(archive,"r:gz") as tf:
                tf.extractall(stage,filter="data")
            if len(list(stage.rglob("llama-server")))!=1:raise RuntimeError("Server executable missing")
            os.replace(stage,dest)
    print("Pinned runtime and public GGUF prepared; no inference performed.",flush=True)
def start():
    model=ROOT/"model.gguf";lockfile=ROOT/"model-lock.json";archive=ROOT/"llama.tar.gz"
    if not lockfile.is_file() or not archive.is_file() or digest(archive)!=ARCHIVE_SHA:raise RuntimeError("Prepare and verify files first")
    lock=json.loads(lockfile.read_text())
    if not model.is_file() or model.stat().st_size!=lock["size"] or digest(model)!=lock["sha256"]:raise RuntimeError("Model hash failed")
    binaries=list((ROOT/"llama").rglob("llama-server"))
    if len(binaries)!=1 or not binaries[0].is_file():raise RuntimeError("Server missing")
    exe=binaries[0]
    # No external provider API or credentials are available to this subprocess.
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        base=pathlib.Path(d);token=secrets.token_hex(32);keyfile=base/"key";keyfile.write_text(token)
        env={"HOME":str(base),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","LD_LIBRARY_PATH":str(exe.parent),"HF_HUB_OFFLINE":"1"}
        p=subprocess.Popen([str(exe),"-m",str(model),"--alias",local_planner.MODEL,"--host","127.0.0.1","--port",str(local_planner.PORT),"--api-key-file",str(keyfile),"--no-webui","--no-context-shift","--ctx-size","8192","--parallel","1","--threads","2","--n-gpu-layers","0"],env=env,cwd=base,stdin=subprocess.DEVNULL)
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
            host=f'{os.environ["CODESPACE_NAME"]}-8765.{os.environ["GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"]}'
            s=flex_dashboard.Server(("127.0.0.1",8765),pilot.DEFAULT_ROOT,(host,"127.0.0.1:8765","localhost:8765"),planner_factory=lambda:local_planner.LocalPlanner(token))
            print("Private dashboard: https://"+host,flush=True)
            try:s.serve_forever()
            finally:s.server_close()
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=10)
                except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=("prepare","serve"));args=ap.parse_args()
    gates()
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    with (pilot.DEFAULT_ROOT/"server-v19.lock").open("a") as exclusive:
        try:fcntl.flock(exclusive,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit("Another V19 session is active")
        if args.action=="prepare":prepare()
        else:start()
