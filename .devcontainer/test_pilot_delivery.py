import unittest, tempfile, json, zipfile
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

class Delivery(unittest.TestCase):
    def test_contract(self):
        for q,fmt in [('תכין לי מצגת על אנרגיה','pptx'),('בנה מצגת PDF על אור','pdf'),('צור קובץ Word','docx'),('make a spreadsheet','xlsx'),('צור שני קבצים x.pdf ו y.pptx','pdf pptx'),('מה זו מצגת?',''),('אל תיצור מצגת',''),('תסביר איך לבנות מצגת',''),('create a deck with 4 slides','pptx')]:
            self.assertEqual(' '.join(p.requested(q)),fmt,q)
    def test_limits(self):
        self.assertLess(p.budget('שלום'),4)
        self.assertEqual(p.budget('פרויקט מורכב עם כמה קבצים'),6)
    def test_map(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p.project(root,dict(action='project',name='proj',files={'foo.py':'import bar\ndef f(): pass','bar.py':'class Thing: pass'}))
            summary=p.project(root,dict(action='inspect',base='proj.zip'))
            self.assertIn('Thing',summary)
            self.assertIn('bar',summary)
    def run_fake(self,replies):
        with tempfile.TemporaryDirectory() as d, patch.object(p,'phase'), patch.object(Path,'cwd',return_value=Path(d)):
            class A:
                def run_conversation(self,guide,conversation_history):
                    return dict(final_response=replies.pop(0))
            return p.execute_request(dict(prompt='צור מצגת של 3 שקופיות בשם tips.pptx על אור',job=1,history=[],notes=[]),A())
    def test_lie(self):
        self.assertEqual(self.run_fake(['Saved tips.pptx']*2)[0],'paused')
    def test_repair(self):
        pages=[dict(title=str(i),text='light') for i in range(3)]
        result=self.run_fake([json.dumps(dict(pages=pages[:1])),json.dumps(dict(pages=pages))])
        self.assertEqual(result[0],'done')
        self.assertIn('tips.pptx',result[1])
    def test_wrong_format(self):
        self.assertEqual(self.run_fake(['{"action":"write","name":"tips.pptx","text":"fake"}']*2)[0],'paused')



class FileBundle(unittest.TestCase):
    def test_owner_download(self):
        import io,uuid,zipfile,threading,http.client,json
        from unittest.mock import patch
        import pilot_chat as app
        from contextlib import closing,ExitStack
        with ExitStack() as stack:
            folder=Path(stack.enter_context(tempfile.TemporaryDirectory()))
            stack.enter_context(patch.object(app,'W',folder))
            stack.enter_context(patch.object(app,'port_ok',threading.Event()))
            stack.enter_context(patch.object(app,'host','localhost',create=True))
            app.port_ok.set()
            chat=str(uuid.uuid4())
            root=folder/chat
            root.mkdir()
            expected={'summary.txt':b'safe','עבודה.csv':b'3,4'}
            for n,data in {**expected,'photo-abc.png':b'personal','input-notes.txt':b'private',
                           'abcd1234-input-test.js.txt':b'private','.pending':b'private'}.items():
                (root/n).write_bytes(data)
            other=folder/str(uuid.uuid4())
            other.mkdir()
            (other/'other.txt').write_text('separate')
            server=stack.enter_context(app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            stack.callback(server.shutdown)
            def get(path,**extra):
                with closing(http.client.HTTPConnection(*server.server_address,timeout=4)) as c:
                    headers={'Host':'localhost','Sec-Fetch-Site':'same-origin','X-Pilot-CSRF':app.csrf}
                    headers.update(extra)
                    c.request('GET',path,headers=headers)
                    r=c.getresponse()
                    return r.status,r.headers,r.read()
            status,h,body=get('/artifacts/'+chat)
            self.assertEqual(status,200)
            self.assertEqual(h.get('X-Pilot-Count'),'2')
            key=h['X-Pilot-Bundle']
            path='/bundle/'+chat
            def download(**kw):
                return get(path,**{'X-Pilot-Bundle':key,**kw})
            for k,v in [('X-Pilot-CSRF','expired'),('Sec-Fetch-Site','none'),('Sec-Fetch-Site','cross-site'),('Origin','https://invalid.example')]:
                self.assertEqual(download(**{k:v})[0],403)
            self.assertNotEqual(get(path)[0],200)
            status,h,body=download()
            self.assertEqual(status,200)
            self.assertEqual(h.get_content_type(),'application/zip')
            self.assertEqual(h['Cache-Control'],'no-store')
            self.assertIn('attachment',h['Content-Disposition'])
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                self.assertEqual({n:z.read(n) for n in z.namelist()},expected)
            (root/'later.txt').write_text('new')
            self.assertEqual(download()[0],409)
            (root/'later.txt').unlink()
            for bad in ['CON.txt','SUMMARY.TXT','foo.']:
                (root/bad).write_text('file')
                self.assertIsNone(get('/artifacts/'+chat)[1].get('X-Pilot-Bundle'))
                (root/bad).unlink()
            (root/'out.txt').hardlink_to(other/'other.txt')
            self.assertIsNone(get('/artifacts/'+chat)[1].get('X-Pilot-Bundle'))
            (root/'out.txt').unlink()
            with (root/'big.dat').open('wb') as f:f.truncate(16_000_001)
            self.assertIsNone(get('/artifacts/'+chat)[1].get('X-Pilot-Bundle'))

if __name__=='__main__':unittest.main()
