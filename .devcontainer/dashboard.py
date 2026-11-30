"""Private Codespaces dashboard; fixed synthetic tasks only."""
import html, http.server, os, pathlib, secrets, threading, urllib.parse, uuid
import pilot

class Dashboard(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, address, root, executor=pilot.invoke, allowed_hosts=()):
        super().__init__(address, Handler)
        self.root=root
        self.executor=executor
        self.allowed_hosts=set(allowed_hosts)
        self.csrf=secrets.token_urlsafe(32)
        self.worker=threading.Lock()

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def reply(self,status,body="",redirect=False):
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        if redirect:self.send_header("Location","/")
        data=body.encode()
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def host_ok(self):
        return self.headers.get("Host","") in self.server.allowed_hosts
    def do_GET(self):
        if not self.host_ok():return self.reply(403)
        if self.path!="/":return self.reply(404)
        db=pilot.open_db(self.server.root)
        try: tasks=pilot.rows(db)
        finally:db.close()
        token=html.escape(self.server.csrf)
        lines=[]
        for t in tasks[-30:][::-1]:
            state=html.escape(t["state"])
            tid=html.escape(t["id"])
            result=html.escape(str(t["result"] or ""))
            action=f'<button name="run" value="{tid}">הפעל משימה</button>' if state=="queued" else ""
            lines.append(f'<article><b>{state}</b><p dir="ltr">{tid[:12]}</p><small>{result}</small>{action}</article>')
        body=''.join(lines) or '<p>אין משימות עדיין</p>'
        self.reply(200,f'''<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent Cloud Pilot</title><style>body{{font:18px system-ui;max-width:650px;margin:auto;padding:20px;background:#161b22;color:#e6edf3}}button,a{{display:block;padding:15px;margin:12px 0;border:1px solid #65758b;border-radius:10px;background:#26394e;color:white;font:inherit;text-align:center;width:100%;box-sizing:border-box}}article{{border:1px solid #435063;padding:12px;margin:12px 0;border-radius:10px;overflow-wrap:anywhere}}small{{color:#b4c1d0}}</style><h1>Agent Cloud Pilot</h1><p>ניסוי מוגבל — נתונים מלאכותיים בלבד</p><form method="post" action="/"><input type="hidden" name="csrf" value="{token}"><button name="new" value="1">צור משימת ניסוי</button>{body}</form><a href="/">רענן מצב</a><p>משימה שמורה לא מופעלת מחדש אוטומטית.</p></html>''')
    def do_POST(self):
        if not self.host_ok() or self.path!="/":return self.reply(403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=1024: return self.reply(400)
            if self.headers.get_content_type()!="application/x-www-form-urlencoded":return self.reply(400)
            q=urllib.parse.parse_qs(self.rfile.read(n).decode(),strict_parsing=True,max_num_fields=2)
            if not secrets.compare_digest(q.pop("csrf",[""])[0],self.server.csrf):return self.reply(403)
            if q=={"new":["1"]}:
                db=pilot.open_db(self.server.root)
                try:pilot.create(db)
                finally:db.close()
            elif set(q)=={"run"} and len(q["run"])==1 and uuid.UUID(q["run"][0]).hex==q["run"][0]:
                if not self.server.worker.acquire(blocking=False):return self.reply(409,"Busy")
                try:threading.Thread(target=self.execute,args=(q["run"][0],),daemon=True).start()
                except BaseException:self.server.worker.release();raise
            else:return self.reply(400)
        except (ValueError,KeyError,UnicodeError):return self.reply(400)
        return self.reply(303,redirect=True)
    def execute(self,tid):
        try:
            db=pilot.open_db(self.server.root)
            try:pilot.run(db,self.server.root,tid,executor=self.server.executor)
            finally:db.close()
        except Exception:pass
        finally:self.server.worker.release()

if __name__=="__main__":
    os.umask(0o077)
    if os.environ.get("CODESPACES")!="true" or os.getuid()==0 or os.environ.get("PILOT_PRIVATE_PORT_CONFIRMED")!="1":
        raise SystemExit("Requires non-root Codespaces and explicit private-port confirmation")
    name=os.environ["CODESPACE_NAME"];domain=os.environ["GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"]
    host=f"{name}-8765.{domain}"
    server=Dashboard(("127.0.0.1",8765),pilot.DEFAULT_ROOT,allowed_hosts=(host,"127.0.0.1:8765","localhost:8765"))
    print("Private dashboard ready: https://"+host,flush=True)
    server.serve_forever()
