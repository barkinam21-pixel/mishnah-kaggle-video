"""Loopback-only fixtures. Never call the provider or open a public port."""
import gzip, json, pathlib, tempfile, threading, time, uuid
from http.client import HTTPConnection
from unittest.mock import patch
import pilot_chat as app

def exercise(root):
    chat=str(uuid.uuid4())
    folder=root/chat
    folder.mkdir()
    (folder/'demo.png').write_bytes(b'preview')
    (folder/'hidden').symlink_to(root/'private')
    (root/'private').write_text('excluded')
    with app.db() as c:
        c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
        c.execute('create table pilot_phase(job integer primary key,label)')
        c.executemany("insert into jobs(chat,prompt,reply,state) values(?,?,?,'done')",
            [(chat,'בקשה '+str(i),('טקסט לדוגמה '+str(i))*55) for i in range(150)])
        c.execute("update jobs set state='running' where id=150")
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    app.port_ok.set()  # private fixture on an ephemeral loopback port
    app.host='127.0.0.1:'+str(server.server_port)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def get(path,**headers):
        conn=HTTPConnection(app.host,timeout=4)
        conn.request('GET',path,headers=headers)
        r=conn.getresponse()
        data=r.read()
        conn.close()
        return r,data
    try:
        r,page=get('/',**{'Accept-Encoding':'gzip'})
        assert gzip.decompress(page)==app.PAGE
        r,data=get('/jobs')
        tag=r.getheader('ETag')
        assert tag and len(json.loads(data))==150
        r,zipped=get('/jobs',**{'Accept-Encoding':'gzip'})
        assert gzip.decompress(zipped)==data
        start=time.perf_counter()
        for _ in range(10):
            r,unchanged=get('/jobs',**{'If-None-Match':tag})
            assert r.status==304 and unchanged==b''
        print('jobs bytes, plain/gzip/unchanged',len(data),len(zipped),len(unchanged))
        print('mean loopback conditional GET ms',round((time.perf_counter()-start)*100,2))
        for label in ('תכנון','ביצוע'):
            app.phase(150,label)
            r,body=get('/jobs',**{'If-None-Match':tag})
            assert r.status==200 and json.loads(body)[-1][-1]==label
            tag=r.getheader('ETag')
        assert json.loads(get('/artifacts/'+chat)[1])==[['demo.png',7]]
        assert get('/artifacts/..')[0].status==400
        assert get('/jobs',**{'Sec-Fetch-Site':'cross-site'})[0].status==403
        print('revision changes, media isolation and origin checks passed')
    finally:
        server.shutdown();server.server_close();app.feed.connection.close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)
        with patch.multiple(app,DB=root/'test.db',W=root,feed=app.JobFeed()):
            exercise(root)
