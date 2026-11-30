"""Offline request-policy prototype. Not a running Hermes proxy."""
MODEL="nvidia/nemotron-3-ultra-550b-a55b:free"
def check_key(meta):
    # Require verified finite zero cap, no reset and no BYOK outside cap.
    if any(type(meta.get(k)) not in (int,float) or meta[k]!=0 for k in ("limit","limit_remaining")):
        raise ValueError("zero spending key not verified")
    if meta.get("limit_reset") is not None or meta.get("include_byok_in_limit") is not True:
        raise ValueError("key policy not verified")
def request_body(messages,meta):
    check_key(meta)
    if not isinstance(messages,list) or not 1<=len(messages)<=40:raise ValueError("messages")
    for m in messages:
        if not isinstance(m,dict) or set(m)!={"role","content"} or m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str):
            raise ValueError("plain text only")
    if sum(len(m["content"]) for m in messages)>20000:raise ValueError("input bound")
    return {"model":MODEL,"messages":messages,"max_tokens":1200,"stream":False,"provider":{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0,"image":0}}}
