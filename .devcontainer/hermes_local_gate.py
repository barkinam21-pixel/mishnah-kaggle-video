"""Hermes preflight only: real context and RAM must be verified before local agent launch."""
import json, os, socket, errno
from pathlib import Path

MODEL="pilot-qwen-local"
CONTEXT=65_536
# Qwen3-4B-Instruct-2507: 36 layers, 8 KV heads, 128 dimensions/head.
def kv_bytes(context, cache="f16"):
    if type(context) is not int or not 1<=context<=262144:raise ValueError("context")
    widths={"f16":2,"q8_0":34/32,"q4_0":18/32}
    if cache not in widths:raise ValueError("cache")
    return int(context*36*8*128*2*widths[cache])

def required_bytes(context=CONTEXT,cache="f16",weights=2_500_000_000):
    # Estimate only, with 2 GiB extra runtime/OS headroom. Not measured peak RSS.
    return weights+kv_bytes(context,cache)+2*1024**3

def check_catalog(catalog, expected_context=None):
    models=catalog.get("data") if isinstance(catalog,dict) else None
    if not isinstance(models,list) or len(models)!=1 or not isinstance(models[0],dict) or models[0].get("id")!=MODEL:raise ValueError("unexpected model")
    meta=models[0].get("meta")
    n_ctx=meta.get("n_ctx") if isinstance(meta,dict) else None
    if expected_context is None:
        if type(n_ctx) is not int or n_ctx<64_000:raise ValueError("Hermes requires verified served context >=64000; never advertise a fictitious window")
    elif expected_context not in (8192,65536) or type(n_ctx) is not int or n_ctx!=expected_context:
        raise ValueError("Served context does not match explicit bounded profile")
    return n_ctx

def require_network_gate(allow_guard=False):
    if os.getuid()==0:raise RuntimeError("Non-root worker required")
    if {name for _,name in socket.if_nameindex()}=={"lo"}:return "namespace"
    if not allow_guard or os.environ.get("PILOT_LOOPBACK_GUARD_REQUIRED")!="1" or not os.environ.get("LD_PRELOAD"):
        raise RuntimeError("Requires loopback-only network namespace or explicit bounded guard")
    # Compatibility defense for the trusted, tool-free synthetic planner only.
    # LD_PRELOAD is not a security boundary for arbitrary programs.
    for family, address in ((socket.AF_INET,("192.0.2.1",9)),(socket.AF_INET6,("2001:db8::1",9,0,0))):
        with socket.socket(family,socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            try:probe.connect(address)
            except OSError as exc:
                if exc.errno!=errno.EPERM:raise RuntimeError("Loopback guard not confirmed") from exc
            else:raise RuntimeError("Loopback guard not confirmed")
    try:socket.getaddrinfo("example.invalid",443)
    except socket.gaierror as exc:
        if exc.errno!=socket.EAI_FAIL:raise RuntimeError("DNS guard not confirmed") from exc
    else:raise RuntimeError("DNS guard not confirmed")
    return "bounded-guard"

def config_candidate(catalog, expected_context=None, allow_guard=False):
    # This is NOT a complete Hermes sandbox or installer.
    n_ctx=check_catalog(catalog,expected_context)
    require_network_gate(allow_guard=allow_guard)
    return {"model":{"provider":"custom","default":MODEL,"base_url":"http://127.0.0.1:8081/v1","context_length":n_ctx,"key_env":"PILOT_LOCAL_SESSION_KEY"},"fallback_providers":[]}

if __name__=="__main__":
    for cache in ("f16","q8_0","q4_0"):
        print(cache,"KV GiB",round(kv_bytes(CONTEXT,cache)/1024**3,2),"estimated total GiB",round(required_bytes(cache=cache)/1024**3,2))
    try:check_catalog({"data":[{"id":MODEL,"meta":{"n_ctx":8192}}]})
    except ValueError:print("HERMES_8K_CONTEXT_REJECTED")
    else:raise AssertionError("unsafe context accepted")
    assert check_catalog({"data":[{"id":MODEL,"meta":{"n_ctx":65536}}]})==65536
    print("HERMES_CONTEXT_PREFLIGHT_FIXTURE_PASS")
