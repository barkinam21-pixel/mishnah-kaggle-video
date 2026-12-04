"""Bind a successful isolated trial to the exact candidate source and target."""
import hashlib,json,os,pathlib,re,tempfile

MODEL_SHA='509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c'
PIN='1c995639c17da957365945abb9967d30c7cc0cca'
SOURCES=('coder7b_promotion.py','coder7b_mobile.py','coder7b_model.py','coder7b_snapshot.py','coder7b_hermes_bridge.py','hermes_mobile_runtime.py','hermes_local_gate.py','local_cpu.py','local_planner.py','model_readiness.py','mobile_queue.py','live_flexible.py','flexible.py','workflow_state.py','autonomous.py','file_tasks.py','acceptance.py','coding_tasks.py','coding_wasi_host.py','coding_wasi_guest.py','coding_syntax.py')
ROOTLESS_SOURCES=('coder7b_socket_guard.py','coder7b_pipe_broker.py')
def fingerprint(root,transport='namespace'):
    root=pathlib.Path(root)
    sources=SOURCES+ROOTLESS_SOURCES if transport=='seccomp-pipe' else SOURCES
    return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources}
def payload(space,root,job,receipt,peak,*,transport='namespace'):
    if transport not in ('namespace','seccomp-pipe'):raise ValueError('Trial transport')
    if not re.fullmatch(r'[0-9a-f]{32}',job):raise ValueError('Trial job ID')
    if not isinstance(receipt,dict) or set(receipt)!={'kind','count','cases_sha256'} or receipt['kind']!='user_cases_v1' or receipt['count']!=3 or not re.fullmatch(r'[0-9a-f]{64}',receipt['cases_sha256']):raise ValueError('Independent receipt')
    if type(peak) is not int or not 0<peak<=7*1024**2:raise ValueError('Combined memory')
    return {'space':space,'model_sha256':MODEL_SHA,'hermes_pin':PIN,'sources':fingerprint(root,transport),'transport':transport,'job':job,'acceptance':receipt,'combined_sampled_rss_kib':peak}
def write_receipt(path,space,root,job,receipt,peak,*,transport='namespace'):
    path=pathlib.Path(path)
    record=payload(space,root,job,receipt,peak,transport=transport)
    fd,tmp=tempfile.mkstemp(prefix='.trial-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(record,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:pathlib.Path(tmp).unlink(missing_ok=True)
def require_receipt(path,space,root,*,transport='namespace'):
    path=pathlib.Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_mode&0o077:
        raise RuntimeError('Private successful candidate trial required before serving')
    record=json.loads(path.read_bytes())
    if record!=payload(space,root,record['job'],record['acceptance'],record['combined_sampled_rss_kib'],transport=transport):
        raise RuntimeError('Trial identity changed; activation refused')
    return record
