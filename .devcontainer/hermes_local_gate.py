"""Hermes preflight only: real context and RAM must be verified before local agent launch."""
import json, socket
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

def check_catalog(catalog):
    models=catalog.get("data") if isinstance(catalog,dict) else None
    if not isinstance(models,list) or len(models)!=1 or not isinstance(models[0],dict) or models[0].get("id")!=MODEL:raise ValueError("unexpected model")
    meta=models[0].get("meta")
    n_ctx=meta.get("n_ctx") if isinstance(meta,dict) else None
    if type(n_ctx) is not int or n_ctx<64_000:raise ValueError("Hermes requires verified served context >=64000; never advertise a fictitious window")
    return n_ctx

def config_candidate(catalog):
    # This is NOT a complete Hermes sandbox or installer.
    # Do not run any agent until all auxiliary lanes/tools/credentials are independently isolated.
    n_ctx=check_catalog(catalog)
    if {name for _,name in socket.if_nameindex()}!={"lo"}:raise RuntimeError("Requires loopback-only network namespace")
    return {"model":{"provider":"custom","default":MODEL,"base_url":"http://127.0.0.1:8081/v1","context_length":n_ctx,"key_env":"PILOT_LOCAL_SESSION_KEY"},"fallback_providers":[]}

if __name__=="__main__":
    for cache in ("f16","q8_0","q4_0"):
        print(cache,"KV GiB",round(kv_bytes(CONTEXT,cache)/1024**3,2),"estimated total GiB",round(required_bytes(cache=cache)/1024**3,2))
    try:check_catalog({"data":[{"id":MODEL,"meta":{"n_ctx":8192}}]})
    except ValueError:print("HERMES_8K_CONTEXT_REJECTED")
    else:raise AssertionError("unsafe context accepted")
    assert check_catalog({"data":[{"id":MODEL,"meta":{"n_ctx":65536}}]})==65536
    print("HERMES_CONTEXT_PREFLIGHT_FIXTURE_PASS")
