"""Owner-only Cloud preview. Three fixed offline jobs, no prompt or service credentials."""
import csv
import io
import json
import threading
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
CHAT = '05af1f14-6552-43bf-beb0-343eb0505b33'
TASKS = ('/remember שם הפרויקט לדוגמה הוא אופק', 'חשב (135+27)*4', '/notes')


def engine(root):
    if root != Path.home() or root != Path.cwd():
        raise RuntimeError('Dedicated pilot home required')
    # Deny outbound sockets, provider commands and other subprocesses in this worker.
    def local_only(event, args):
        if event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn', 'os.system')):
            raise PermissionError('Local jobs only')
    sys.addaudithook(local_only)
    sys.path.insert(0, str(HERE))
    import pilot_chat as p
    p.DB = root/'demo.sqlite'
    return p


def run(p, action):
    import fcntl
    if action not in ('read','run'):
        raise ValueError()
    with open('transaction.lock','a') as lock, p.db() as db:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db.execute('create table if not exists jobs(id integer primary key,chat,prompt,reply,state)')
        db.execute('create table if not exists notes(id integer primary key,note,active)')
        queries = db.execute('select id,chat,prompt,state from jobs order by id').fetchall()
        if queries and ([(i,c,q) for i,c,q,_ in queries] != [
                (i,CHAT,q) for i,q in enumerate(TASKS,1)] or
                any(state not in ('queued','done') for *_,state in queries)):
            raise RuntimeError('Unexpected queue')
        if not queries:
            if action == 'read':
                return []
            # Never write over a previous snapshot. Check the idle DB before accepting work.
            with sqlite3.connect('before.sqlite') as backup:
                if not backup.execute('pragma page_count').fetchone()[0]:
                    db.backup(backup)
                if (backup.execute('pragma integrity_check').fetchone()!=('ok',) or
                    backup.execute('select count(*) from jobs').fetchone()!=(0,)):
                    raise RuntimeError('Unknown backup')
            db.executemany("insert into jobs values (?,?,?,null,'queued')",
                           [(i,CHAT,q) for i,q in enumerate(TASKS,1)])
            db.commit()
        # For these exact three commands work() commits the effect and reply together.
        # Reopen can safely finish a previously accepted batch after process loss.
        for i, in db.execute("select id from jobs where state='queued' order by id").fetchall():
            p.work(i)
        rows = db.execute("select prompt,reply from jobs where state='done' order by id").fetchall()
        if len(rows)!=3:
            raise RuntimeError('Batch incomplete')
        return rows


def invoke(root, action):
    if action not in ('read','run'):
        raise ValueError()
    proc = subprocess.run([sys.executable,'-ISB',str(HERE/'demand_pilot.py'),'worker',action],
                          cwd=root,env={'HOME':str(root),'LANG':'C.UTF-8'},
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          check=True,timeout=6)
    return json.loads(proc.stdout)


def address(host):
    if not re.fullmatch(r'[a-z0-9]+--3000--preview\.chatgpt\.site',host):
        raise ValueError('Exact configured owner-only preview required')
    return ('0.0.0.0',3000)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def reply(self,code,body=b'',mime='text/plain'):
        self.send_response(code)
        self.send_header('Content-Type',mime if mime=='image/png' else mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; manifest-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Referrer-Policy','no-referrer')
        if mime=='text/csv':
            self.send_header('Content-Disposition','attachment; filename="Hermes-demo.csv"')
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        if self.headers.get_all('Host') != [self.server.allowed]:
            return self.reply(403)
        if self.headers.get('Transfer-Encoding') or self.headers.get_all('Content-Length', ['0'])!=['0']:
            return self.reply(400)
        if self.command=='GET':
            asset={'/':('demand.html','text/html'),'/client.js':('demand.js','text/javascript'),
                   '/style.css':('demand.css','text/css'),
                   '/demand.webmanifest':('demand.webmanifest','application/manifest+json'),
                   '/demo192.png':('demo192.png','image/png'),
                   '/demo512.png':('demo512.png','image/png')}.get(self.path)
            if asset:
                return self.reply(200,(HERE/asset[0]).read_bytes(),asset[1])
            if self.path not in ('/history','/report.csv'):
                return self.reply(404)
        elif (self.path!='/run' or self.headers.get_all('Origin')!=[self.server.origin] or
              self.headers.get_all('X-Hermes-Demo')!=['1']):
            return self.reply(403)
        if self.headers.get_all('Sec-Fetch-Site')!=['same-origin']:
            return self.reply(403)
        try:
            with self.server.workers:
                rows=invoke(self.server.root,'run' if self.command=='POST' else 'read')
        except (OSError,ValueError,subprocess.SubprocessError):
            return self.reply(503)
        if self.path=='/report.csv':
            if not rows:
                return self.reply(404)
            stream=io.StringIO()
            writer=csv.writer(stream)
            writer.writerow(['משימה','תוצאה'])
            writer.writerows(rows)
            return self.reply(200,stream.getvalue().encode('utf-8-sig'),'text/csv')
        self.reply(200,json.dumps(rows).encode(),'application/json')

    do_GET=do_POST=handle_request


def serve(host, root, *, loopback=False):
    root.mkdir(mode=0o700,exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077 or root.stat().st_uid!=os.getuid():
        raise PermissionError('Isolated storage required')
    addr=('127.0.0.1',0) if loopback else address(host)
    with ThreadingHTTPServer(addr,Handler) as server:
        server.workers=threading.BoundedSemaphore(2)
        server.root=root
        server.allowed=f'127.0.0.1:{server.server_port}' if loopback else host
        server.origin=('http://' if loopback else 'https://')+server.allowed
        print(server.origin,flush=True)
        server.serve_forever()


if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)==3 and sys.argv[1]=='worker':
        print(json.dumps(run(engine(Path.cwd()),sys.argv[2])))
    elif sys.argv[1:]==['preview']:
        serve(os.environ['CODEX_PREVIEW_HOST'],HERE/'.isolated-demo')
    else:
        raise SystemExit('Owner preview or isolated worker only')
