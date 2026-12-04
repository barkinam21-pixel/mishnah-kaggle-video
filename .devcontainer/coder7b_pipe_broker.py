"""Experimental fixed-route pipe RPC; no configurable destination or external transport."""
import base64,http.client,json,os,pathlib,socket,stat,threading
MAX_REQUEST=128*1024
MAX_RESPONSE=512*1024
QUEUE_POST_LIMIT=6
MODEL='pilot-coder7b-trial'
ENDPOINT='http://127.0.0.1:8081'
class UnixHTTP(http.client.HTTPConnection):
    def __init__(self,path,timeout=180):
        super().__init__('localhost',timeout=timeout)
        self.path=str(path)
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)

def local_request(path,token,method,route,body=None,timeout=180):
    if method=='GET' and route=='/v1/models' and body is None:pass
    elif method=='POST' and route=='/v1/chat/completions' and isinstance(body,bytes):
        if len(body)>MAX_REQUEST:raise ValueError('Request too large')
        data=json.loads(body)
        if data.get('model')!=MODEL or type(data.get('max_tokens')) is not int or not 0<data['max_tokens']<=1024 or data.get('tools') or data.get('functions'):
            raise ValueError('Model, token or tool restriction')
        if not isinstance(data.get('messages'),list):raise ValueError('Missing messages')
    else:raise ValueError('Forbidden broker route')
    conn=UnixHTTP(path,timeout)
    try:
        conn.request(method,route,body,{'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        resp=conn.getresponse()
        raw=resp.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:raise ValueError('Response too large')
        return resp.status,resp.getheader('Content-Type','application/json'),raw
    finally:conn.close()

def line_read(f,limit):
    line=f.readline(limit+1)
    if not line or len(line)>limit or not line.endswith(b'\n'):raise ValueError('Invalid RPC frame')
    return json.loads(line)
def line_write(f,obj):
    f.write(json.dumps(obj,separators=(',',':')).encode()+b'\n');f.flush()

class Broker:
    def __init__(self,root,model_socket,token,*,post_limit=1):
        if type(post_limit) is not int or not 1<=post_limit<=QUEUE_POST_LIMIT:
            raise ValueError('Invalid broker inference limit')
        self.post_limit=post_limit
        self.root=pathlib.Path(root);self.root.mkdir(mode=0o700)
        self.model_socket=pathlib.Path(model_socket)
        self.token=token;self.posts=0;self.gets=0;self.error=None
        self.req=self.root/'req';self.res=self.root/'res'
        os.mkfifo(self.req,0o600);os.mkfifo(self.res,0o600)
        self.inp=os.fdopen(os.open(self.req,os.O_RDWR),'rb')
        self.out=os.fdopen(os.open(self.res,os.O_RDWR),'wb')
        self.thread=threading.Thread(target=self.run,daemon=True)
    def start(self):self.thread.start()
    def run(self):
        try:
            while True:
                q=line_read(self.inp,MAX_REQUEST*2)
                if not isinstance(q,dict) or set(q)!={'method','route','body'}:raise ValueError('Invalid broker request')
                method,route=q['method'],q['route']
                if method=='GET':
                    self.gets+=1
                    if self.gets>8:raise ValueError('Catalog request limit')
                elif method=='POST':
                    if self.posts>=self.post_limit:raise ValueError('Inference request limit')
                    self.posts+=1
                else:raise ValueError('Invalid broker method')
                body=base64.b64decode(q['body'],validate=True) if q['body'] is not None else None
                status,ctype,raw=local_request(self.model_socket,self.token,method,route,body)
                line_write(self.out,{'status':status,'ctype':ctype,'body':base64.b64encode(raw).decode()})
        except Exception as exc:
            self.error=type(exc).__name__
            try:line_write(self.out,{'error':'Broker rejected request'})
            except Exception:pass

def install_httpx(root):
    """Only these two exact routes get IPC transport; no socket fallback."""
    import httpx,asyncio
    root=pathlib.Path(root)
    for path in (root/'req',root/'res'):
        if not stat.S_ISFIFO(path.lstat().st_mode):raise RuntimeError('Expected private FIFO')
    inp=(root/'res').open('rb');out=(root/'req').open('wb')
    lock=threading.Lock()
    def exchange(request):
        # Exact origin and path: no redirects, query, credentials or URL override.
        if str(request.url) not in (ENDPOINT+'/v1/models',ENDPOINT+'/v1/chat/completions'):
            raise httpx.ConnectError('Nonlocal destination refused',request=request)
        route=request.url.path
        body=request.read()
        if len(body)>MAX_REQUEST:raise ValueError('Request too large')
        with lock:
            line_write(out,{'method':request.method,'route':route,'body':base64.b64encode(body).decode() if body else None})
            r=line_read(inp,MAX_RESPONSE*2)
        if set(r)!={'status','ctype','body'}:raise httpx.ConnectError('Broker refused request',request=request)
        return httpx.Response(r['status'],headers={'content-type':r['ctype']},content=base64.b64decode(r['body'],validate=True),request=request)
    def sync(self,request):return exchange(request)
    async def async_(self,request):
        await request.aread()
        return await asyncio.to_thread(exchange,request)
    httpx.HTTPTransport.handle_request=sync
    httpx.AsyncHTTPTransport.handle_async_request=async_
