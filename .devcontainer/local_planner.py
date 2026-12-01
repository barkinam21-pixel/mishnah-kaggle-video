"""V19: bounded task planner using only a fixed loopback llama-server.

No provider credentials, redirects, environment proxy or remote fallback.
"""
import http.client
import json
import live_flexible

HOST="127.0.0.1"
PORT=8081
MODEL="pilot-qwen-local"
MAX_RESPONSE=128*1024

class LocalPlanner:
    def __init__(self,token,port=PORT):
        if type(token) is not str or len(token)<32 or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError("Local server token required")
        if type(port) is not int or not 1<=port<=65535:raise ValueError("port")
        self.token=token
        self.port=port
        self.calls=0

    def ask(self,phase,data):
        if self.calls>=5:raise RuntimeError("Local call budget exhausted")
        prompt=live_flexible.build_prompt(phase,data)
        body=json.dumps({"model":MODEL,"messages":[{"role":"system","content":"You are a bounded synthetic task planner. Do not call tools. Follow the required response format."},{"role":"user","content":prompt}],"stream":False,"temperature":0.2,"max_tokens":768},ensure_ascii=False).encode()
        self.calls+=1
        conn=http.client.HTTPConnection(HOST,self.port,timeout=180)
        try:
            conn.request("POST","/v1/chat/completions",body,{"Content-Type":"application/json","Authorization":"Bearer "+self.token})
            r=conn.getresponse()
            if r.status!=200:raise RuntimeError("Local model rejected request")
            raw=r.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:raise ValueError("response size")
            data=json.loads(raw)
            if data.get("model")!=MODEL:raise ValueError("unexpected model")
            choices=data.get("choices")
            if not isinstance(choices,list) or len(choices)!=1:raise ValueError("choices")
            choice=choices[0];msg=choice.get("message",{})
            if choice.get("finish_reason")!="stop" or msg.get("tool_calls"):raise ValueError("incomplete or tool response")
            result=msg.get("content")
            if not isinstance(result,str) or not 0<len(result.strip())<=800:raise ValueError("response bound")
            return result.strip()
        finally:
            conn.close()
