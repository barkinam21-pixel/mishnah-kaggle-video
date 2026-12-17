"""Offline upgrade checks. No keys, remote services or production data."""
import tempfile, pathlib, threading, uuid, io, wave, json
import pilot_chat as p
from PIL import Image
def check(root):
    for n in [192,512]:
        assert Image.open(io.BytesIO(p.icon(n))).size==(n,n)
    assert p.relevant('תקלה בנגן',['מזג אוויר','תקלה ישנה'],1)==['תקלה ישנה']
    assert ('נתונים','דוח') in p.remember_context('נתונים',[('א','ב')]*5+[('נתונים','דוח')])
    op=dict(action='project',name='site',files={'src/index.py':'print(1)','data.json':'[]'})
    p.project(root,op)
    op.update(base='site.zip',files={'src/index.py':'print(2)'})
    new=p.project(root,op).split()[1]
    for i,name in enumerate(['site.zip',new],1):
        assert p.project(root,dict(action='inspect',base=name,path='src/index.py'))==f'print({i})'
    for bad in [{'../key':'x'},{'src/bad.py':'if :'}, {'bad.json':'[x'}]:
        try:p.project(root,dict(op,files=bad))
        except (ValueError,SyntaxError):pass
        else:raise AssertionError(bad)
    assert len(p.files(root))==2
    pages=[dict(text='בדיקה',shapes=[['oval',[i,120,i+50,170],'#99bbff']]) for i in (10,70)]
    for ext in ('gif','png','pdf','wav','mp4'):
        p.render(root,dict(name='demo',format=ext,pages=pages[:1] if ext=='png' else pages,tones=[440,660]))
    assert (root/'demo.mp4').read_bytes()[4:8]==b'ftyp'
    assert Image.open(root/'demo.gif').n_frames==2
    assert Image.open(root/'demo.png').size==(960,540)
    assert (root/'demo.pdf').read_bytes().startswith(b'%PDF')
    with wave.open(str(root/'demo.wav')) as w:assert w.getnframes()==8000
    print('context, versioning, invalid edits and five media formats passed')
def browser(root):
    from playwright.sync_api import sync_playwright
    p.W=root;p.DB=root/'test.db'
    srv=p.ThreadingHTTPServer(('127.0.0.1',0),p.Handler)
    p.port_ok.set()  # private fixture on an ephemeral loopback port
    p.host='127.0.0.1:'+str(srv.server_port)
    with p.db() as c:
        c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
        c.execute('create table pilot_phase(job integer primary key,label)')
        p.init_recovery(c)
        c.execute('insert into jobs values(1,?,?,NULL,"running")',(str(uuid.uuid4()),'בדיקת התקדמות'))
    p.phase(1,'תכנון')
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as api:
            b=api.chromium.launch(executable_path='/usr/bin/chromium')
            for width in (360,1280):
                page=b.new_page(viewport={'width':width,'height':800})
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_default_timeout(3500)
                page.goto('http://'+p.host+'/#home')
                page.click('#resume')
                page.locator('progress').wait_for()
                assert 'תכנון' in page.locator('main').inner_text()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert page.evaluate('navigator.serviceWorker.ready.then(x=>!!x.active)')
                assert len(page.evaluate("fetch('/manifest.webmanifest').then(r=>r.json())")['icons'])==2
                page.fill('textarea','טיוטה')
                page.click('#new')
                page.wait_for_function('document.querySelector("select").options.length===2')
                assert not page.input_value('textarea')
                page.select_option('select',index=0)
                assert page.input_value('textarea')=='טיוטה'
                page.click('#tasks')
                assert page.locator('dialog').is_visible()
                assert not errors,errors
                page.close()
            b.close()
        print('360px and desktop, worker, task progress, manifest, draft isolation passed')
    finally:p.port_ok.clear();srv.shutdown();srv.server_close()
def offline(root):
    import os, subprocess, urllib.request, sys
    from unittest.mock import patch
    p.DB=root/'offline.db';p.W=root
    with p.db() as c:
        c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
        c.execute('create table notes(id integer primary key,note,active)')
        c.execute('create table pilot_phase(job integer primary key,label)')
        p.init_recovery(c)
    chat=str(uuid.uuid4())
    for i,cmd in enumerate(['/remember hello','/undo','/versions','/restore 1','/notes'],1):
        with p.db() as c:c.execute("insert into jobs values(?,?,?,NULL,'queued')",(i,chat,cmd))
        p.work(i)
    with p.db() as c:
        assert c.execute('select active from notes order by id').fetchall()==[(0,),(1,)]
        assert c.execute('select reply from jobs where id=5').fetchone()==('hello',)
    calls=[]
    def fake(argv,**kw):
        assert argv[-1]=='critique' and 'GITHUB_TOKEN' not in kw['env']
        assert kw['cwd']==kw['env']['HOME'] and kw['cwd'] not in calls
        calls.append(kw['cwd'])
        return subprocess.CompletedProcess(argv,0,'REVIEW="ok"')
    with patch.dict(os.environ,dict(LANG='C.UTF-8',GITHUB_TOKEN='fake',OPENCODE_GO_API_KEY='demo')),patch.object(subprocess,'run',fake):
        assert p.reviews('demo')==['ok','ok'] and len(calls)==2
    srv=p.ThreadingHTTPServer(('127.0.0.1',0),p.Handler)
    p.port_ok.set()  # private fixture on an ephemeral loopback port
    p.host='127.0.0.1:'+str(srv.server_port)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    def get(path):return urllib.request.urlopen('http://'+p.host+path).read()
    try:
        manifest=json.loads(get('/manifest.webmanifest'))
        for item in manifest['icons']:
            assert Image.open(io.BytesIO(get(item['src']))).width==int(item['sizes'].split('x')[0])
        assert len(json.loads(get('/jobs'))[0])==5
        for js in (get('/sw.js'),get('/').split(b'<script>')[1].split(b'</script>')[0]):
            subprocess.run(['node','--check'],input=js,check=True)
    finally:srv.shutdown();srv.server_close()
    print('rollback, simulated reviewer isolation, HTTP icons, manifest, JS syntax and job schema passed')

if __name__=='__main__':
    import sys
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        check(root)
        offline(root)
        if '--browser' in sys.argv:browser(root)
