"""Exercise real service-worker and page navigation with a local GitHub stand-in."""
import shutil,pathlib,tempfile,threading,time
from unittest.mock import patch
import pilot_chat as p
from playwright.sync_api import sync_playwright

def exercise():
    with tempfile.TemporaryDirectory() as d, patch.object(p,'DB',pathlib.Path(d)/'jobs.sqlite'),patch.object(p,'feed',p.JobFeed()),patch.object(p,'port_ok',threading.Event()),patch.object(p,'host','',create=True):
        p.port_ok.set()
        with p.db() as c:
            c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            c.execute('create table pilot_phase(job integer primary key,label)')
            p.init_recovery(c)
        with p.ThreadingHTTPServer(('127.0.0.1',8765),p.Handler) as srv,sync_playwright() as pw:
            p.host='127.0.0.1:'+str(srv.server_port)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            browser=pw.chromium.launch(executable_path=shutil.which('chromium'),ignore_default_args=["--disable-popup-blocking"])
            try:
                ctx=browser.new_context(viewport={'width':360,'height':780},is_mobile=True,has_touch=True)
                visited=[]
                def start(route):
                    visited.append(route.request.url)
                    route.fulfill(content_type='text/html',body='Simulated start')
                ctx.route('https://github.com/**',start)
                errors=[]
                ctx.on('page',lambda page:page.on('pageerror',lambda e:errors.append(str(e))))
                page=ctx.new_page()
                ctx.set_default_timeout(6500)
                url='http://'+p.host+'/home'
                page.goto('http://'+p.host+'/entry?source=phone')
                page.wait_for_url(url)
                page.wait_for_function("!!navigator.serviceWorker.controller && !!csrf")
                p.port_ok.clear()
                page.reload()
                page.locator('#start').wait_for()
                assert not visited
                with ctx.expect_page() as child:
                    page.locator('#start').tap()
                wait=child.value
                wait.wait_for_url('**/home?joining')
                wait.get_by_text('מכין את השיחה…').wait_for()
                assert visited==['https://github.com/codespaces/fluffy-disco-xr9x5v466q99h9qw'],visited
                assert wait.evaluate('window.opener===null && document.documentElement.scrollWidth<=innerWidth')
                stamp=time.monotonic()
                p.port_ok.set()
                wait.wait_for_url(url)
                wait.wait_for_function('!!csrf')
                print('Joined in %.2fs after simulated readiness'%(time.monotonic()-stamp))
                box=wait.locator('form textarea')
                box.fill('טיוטה בזמן ניתוק')
                p.port_ok.clear()
                wait.evaluate('refresh()')
                wait.locator('#connect').wait_for()
                assert box.input_value()=='טיוטה בזמן ניתוק'
                p.port_ok.set()
                wait.evaluate("window.dispatchEvent(new Event('online'))")
                wait.wait_for_function('!!csrf && document.querySelector("#connect").hidden')
                with patch.object(p,'csrf','new-secret'):
                    wait.locator('#send').tap()
                    wait.wait_for_function('!document.querySelector("form textarea").value')
                    with p.db() as c:assert c.execute('select prompt from jobs').fetchall()==[('טיוטה בזמן ניתוק',)]
                current=wait.evaluate("chat")
                wait.close()
                reopened=ctx.new_page()
                reopened.goto('http://'+p.host+'/entry')
                reopened.wait_for_function('!!csrf')
                assert reopened.evaluate("chat")==current
                reopened.locator('form textarea').fill('טיוטה')
                ctx.set_offline(True)
                reopened.get_by_text('ממתין לרשת',exact=False).wait_for(timeout=900)
                ctx.set_offline(False)
                reopened.wait_for_function('!!csrf && !document.querySelector("#status").textContent.includes("ממתין לרשת")')
                assert reopened.locator('form textarea').input_value()=='טיוטה'
                with p.db() as c:assert c.execute('select count(*) from jobs').fetchone()==(1,)
                assert not errors,errors
                print('Tab isolation, offline draft, reconnect, csrf rotation and single enqueue passed')
            finally:browser.close();p.port_ok.clear();srv.shutdown()
if __name__=='__main__':exercise()
