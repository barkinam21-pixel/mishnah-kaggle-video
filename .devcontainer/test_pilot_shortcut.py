"""Real Chrome with a stopped loopback server and a local sign-in stand-in only."""
import json, pathlib, shutil, sys, tempfile, threading, time
from unittest.mock import patch
from contextlib import closing
import gc
from playwright.sync_api import sync_playwright
import pilot_chat as p


def run(width):
    visits = []
    class Gateway(p.Handler):
        expired = False
        def do_GET(self):
            if self.path == '/jobs' and self.expired:
                self.send_error(401)
                return
            if self.path == '/entry' and self.expired:
                visits.append('login')
                self.send_response(302)
                self.send_header('Location', '/identity')
                self.end_headers()
                return
            if self.path == '/identity':
                Gateway.expired = False
                self.send_response(302)
                self.send_header('Location','/entry')
                self.end_headers()
                return
            return super().do_GET()
    def start():
        server = p.ThreadingHTTPServer(('127.0.0.1',8765), Gateway)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    def stop(server):
        server.shutdown()
        server.server_close()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw, \
            patch.object(p,'DB',pathlib.Path(folder)/'demo.sqlite'), \
            patch.object(p,'feed',p.JobFeed()), patch.object(p,'port_ok',threading.Event()), \
            patch.object(p,'host','127.0.0.1:8765',create=True):
        p.port_ok.set()  # local fixture only
        with closing(p.db()) as db, db:
            db.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            db.execute('create table pilot_phase(job integer primary key,label)')
            p.init_recovery(db)
        opts = {'channel':'chrome'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
        browser = pw.chromium.launch(args=['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'], **opts)
        ctx = browser.new_context(viewport={'width':width,'height':750},has_touch=width<500,is_mobile=width<500)
        ctx.set_default_timeout(30000 if sys.platform=="win32" else 6500)
        url = 'http://'+p.host+'/entry'
        srv = start()
        try:
            old = ctx.new_page()
            old.goto(url,wait_until='domcontentloaded')
            old.wait_for_function("!!navigator.serviceWorker.controller && !!csrf")
            chat = old.evaluate('chat')
            old.close()
            stop(srv)
            srv = None
            page = ctx.new_page()
            page.goto(url,wait_until='domcontentloaded')
            page.get_by_text('השרת עדיין לא זמין').wait_for()
            assert page.url == url and len(ctx.pages)==1
            srv = start()
            t = time.monotonic()
            page.wait_for_url('**/home')
            page.wait_for_function('!!csrf')
            joined = round((time.monotonic()-t)*1000)
            assert page.evaluate('chat')==chat
            box = page.locator('form textarea')
            box.fill('טיוטת בדיקה — ללא שליחה')
            page.evaluate("drafts.set('12121212-1234-1234-1234-123456789012','another')")
            Gateway.expired = True
            page.evaluate('void refresh()')
            page.wait_for_function('!!csrf && performance.getEntriesByType("navigation")[0].redirectCount>=2')
            assert page.evaluate('chat')==chat and len(ctx.pages)==1 and visits==['login']
            assert page.evaluate("drafts.get('12121212-1234-1234-1234-123456789012')")=='another'
            assert box.input_value()=='טיוטת בדיקה — ללא שליחה'
            assert page.evaluate('sessionStorage.getItem("interruptedDraft")') is None
            with closing(p.db()) as db, db:
                assert db.execute('select count(*) from jobs').fetchone()==(0,)
            print(json.dumps(dict(browser=browser.version,platform=sys.platform,width=width,
                same_chat=True,tabs=len(ctx.pages),logins=len(visits),unsent_draft=True,
                jobs=0,loopback_rejoin_ms=joined)),flush=True)
        finally:
            browser.close()
            if srv:stop(srv)
            if p.feed.connection:p.feed.connection.close()
            gc.collect()


if __name__=='__main__':
    for width in ([1366] if sys.platform=='win32' else [360,1366]):
        run(width)
