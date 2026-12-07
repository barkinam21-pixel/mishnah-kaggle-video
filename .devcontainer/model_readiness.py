"""Bounded local catalog readiness. No external requests or provider fallback."""
import http.client
import json
import secrets
import time

MAX_BODY=128*1024

def _get(port,key,timeout):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    try:
        c.request("GET","/v1/models",headers={"Authorization":"Bearer "+key})
        response=c.getresponse()
        raw=response.read(MAX_BODY+1)
        if len(raw)>MAX_BODY:raise ValueError("Model list too large")
        return response.status,raw
    finally:
        c.close()

def _reason(raw):
    # Do not echo untrusted response bodies or credentials into logs.
    try:
        parsed=json.loads(raw)
        error=parsed.get("error") if isinstance(parsed,dict) else None
        if isinstance(error,dict):
            if error.get("message")=="Loading model" and error.get("code")==503:
                return "loading_model"
            if error.get("type")=="unavailable_error":return "unavailable"
            if error.get("type") in ("authentication_error","permission_error"):
                return "authorization"
    except (ValueError,UnicodeError):pass
    return "other_response"

def verify(token,model,port,timeout=30,process=None,*,get=None):
    if not isinstance(token,str) or len(token)!=64 or any(ch not in "0123456789abcdef" for ch in token):
        raise ValueError("Invalid ephemeral model key")
    if not 0<timeout<=120:raise ValueError("Readiness timeout bound")
    if get is None:get=_get
    deadline=time.monotonic()+timeout
    delay=.25
    invalid="invalid-"+secrets.token_hex(16)
    last="not_connected"
    def remaining():
        if process is not None and process.poll() is not None:
            raise RuntimeError("Owned model server exited (code %s)"%process.returncode)
        left=deadline-time.monotonic()
        if left<=0:raise RuntimeError("Model catalog readiness timeout: "+last)
        return min(5,left)
    while True:
        try:
            status,raw=get(port,invalid,remaining())
            last="wrong_key_http_%s_%s"%(status,_reason(raw))
            print("V29_CATALOG_PROBE",last,flush=True)
            if status==503:
                pass
            elif status not in (401,403):
                raise RuntimeError("Model endpoint does not reject wrong key: "+last)
            else:
                status,raw=get(port,token,remaining())
                last="valid_key_http_%s_%s"%(status,_reason(raw))
                print("V29_CATALOG_PROBE",last,flush=True)
                if status==200:
                    catalog=json.loads(raw)
                    models=catalog.get("data") if isinstance(catalog,dict) else None
                    if not isinstance(models,list) or len(models)!=1 or not isinstance(models[0],dict) or models[0].get("id")!=model:
                        raise RuntimeError("Unexpected model identity")
                    remaining()
                    return catalog
                if status!=503:
                    raise RuntimeError("Authenticated model listing failed: "+last)
        except (OSError,http.client.RemoteDisconnected,http.client.IncompleteRead) as exc:
            # Refused connections and temporary transport errors during startup.
            # PermissionError is not a transient loading error.
            if isinstance(exc,PermissionError):raise
            last="transport_"+type(exc).__name__
            print("V29_CATALOG_PROBE",last,flush=True)
        left=remaining()
        time.sleep(min(delay,left))
        delay=min(delay*2,4)
