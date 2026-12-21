"""A real local browser, simulated login and real SQLite commit before lost acknowledgement."""
from contextlib import closing
import gc
import http.client
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

import pilot_chat as app


class Receipts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name,value in [('DB',Path(tmp.name)/'jobs.db'),('feed',app.JobFeed()),
                           ('host','127.0.0.1:8765'),('port_ok',threading.Event())]:
            p=patch.object(app,name,value,create=True)
            p.start()
            self.addCleanup(p.stop)
        app.port_ok.set()
        with closing(app.db()) as db, db:
            db.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            db.execute('create table pilot_phase(job integer primary key,label)')
            app.init_recovery(db)
        self.posts=[]
        self.logins=0
        self.checks=0
        self.expired=False
        self.loss=None
        case=self

        class Gateway(app.Handler):
            def do_GET(self):
                if self.path=='/receipt':case.checks+=1
                if case.expired and self.path=='/jobs':return self.send_error(401)
                if case.expired and self.path=='/entry':
                    case.logins+=1
                    case.expired=False
                    self.send_response(302)
                    self.send_header('Location','/entry')
                    self.end_headers()
                    return
                super().do_GET()

            def do_POST(self):
                case.posts.append(self.path)
                if case.loss=='before':
                    case.expired=True
                    return self.send_error(401)
                super().do_POST()

            def send(self,*args,**kwargs):
                if self.command=='POST' and case.loss=='after':
                    case.expired=True
                    return self.send_error(401)
                super().send(*args,**kwargs)

        self.server=app.ThreadingHTTPServer(('127.0.0.1',8765),Gateway)
        # Join open SSE requests before Windows tries to remove the SQLite file.
        self.server.daemon_threads=False
        self.addCleanup(self.stop)
        app.host='127.0.0.1:'+str(self.server.server_port)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def stop(self):
        app.port_ok.clear()
        self.server.shutdown()
        self.server.server_close()
        if app.feed.connection:app.feed.connection.close()
        gc.collect()

    def test_boundary(self):
        chat,request=str(uuid.uuid4()),str(uuid.uuid4())
        with closing(app.db()) as db,db:
            db.execute("insert into jobs values (21,?,'demo','ok','done')",(chat,))
            db.execute('insert into pilot_requests values(?,21)',(request,))
        def check(target=chat,req=request,token=app.csrf,site='same-origin',path='/receipt'):
            conn=http.client.HTTPConnection(app.host,timeout=3)
            with closing(conn):
                conn.request('GET',path,headers={'Sec-Fetch-Site':site,'X-Pilot-CSRF':token,
                             'X-Pilot-Chat':target,'X-Pilot-Request':req})
                response=conn.getresponse()
                return response.status, response.read()
        self.assertEqual(check(site='cross-site')[0],403)
        self.assertEqual(check(token='wrong')[0],403)
        self.assertEqual(check(path='/receipt?request=none')[0],404)
        self.assertEqual(check(req='invalid')[0],400)
        self.assertEqual(check(),(200,b'{"id": "21"}'))
        self.assertEqual(check(target=str(uuid.uuid4())),(200,b'{"id": null}'))
        app.port_ok.clear()
        self.assertEqual(check()[0],503)

    def test_auth_during_send(self):
        from playwright.sync_api import sync_playwright
        opts={'channel':'chrome'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(args=['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],**opts)
            try:
                for loss in ('before','after'):
                    with self.subTest(loss=loss):
                        self.loss=loss
                        prev_posts=len(self.posts)
                        prev_checks=self.checks
                        prev_logins=self.logins
                        ctx=browser.new_context(viewport={'width':390,'height':780})
                        page=ctx.new_page()
                        page.set_default_timeout(25000 if sys.platform=='win32' else 3200)
                        page.goto('http://'+app.host+'/entry',wait_until='domcontentloaded')
                        page.wait_for_function('!!csrf && !!navigator.serviceWorker.controller')
                        chat=page.evaluate('chat')
                        text='בדיקת שליחה '+loss
                        box=page.locator('form textarea')
                        box.fill(text)
                        with page.expect_response(lambda r:r.url.endswith('/receipt') and r.status==200):
                            page.locator('#send').click()
                        page.wait_for_function('!!csrf && !document.querySelector("#send").disabled')
                        self.assertEqual(self.logins-prev_logins,1)
                        self.assertEqual(len(ctx.pages),1)
                        self.assertEqual(page.evaluate('chat'),chat)
                        self.assertEqual(len(self.posts)-prev_posts,1)
                        if loss=='before':
                            self.assertEqual(box.input_value(),text)
                            page.wait_for_function('attempted.get(chat)?.checked')
                            page.evaluate("previous='';refresh()")
                            self.assertEqual(self.checks-prev_checks,1)
                            key=page.evaluate('attempted.get(chat).request')
                            with closing(app.db()) as db:
                                self.assertEqual(db.execute('select count(*) from jobs where chat=?',(chat,)).fetchone(),(0,))
                            self.loss=None
                            page.locator('#send').click()
                            page.wait_for_function('!document.querySelector("form textarea").value')
                            with closing(app.db()) as db:
                                self.assertTrue(db.execute('select 1 from pilot_requests where request=?',(key,)).fetchone())
                        else:
                            page.wait_for_function('!document.querySelector("form textarea").value')
                        self.assertIsNone(page.evaluate('sessionStorage.getItem("interruptedDraft")'))
                        with closing(app.db()) as db:
                            self.assertEqual(db.execute('select prompt from jobs where chat=?',(chat,)).fetchall(),[(text,)])
                        print(json.dumps(dict(platform=sys.platform,browser=browser.version,loss=loss,
                            tabs=len(ctx.pages),login=1,automatic_reposts=0,manual_retry=int(loss=='before'),jobs=1)),flush=True)
                        ctx.close()
            finally:browser.close()

if __name__=='__main__':unittest.main()
