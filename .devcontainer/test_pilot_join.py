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
                page.locator('#start').tap()
                wait=page
                wait.wait_for_url('**/home?joining')
                wait.get_by_text('מכין את השיחה…').wait_for()
                assert not visited and len(ctx.pages)==1,visited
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
                ctx.set_offline(True)
                reopened.reload()
                reopened.get_by_text('ממתין לחיבור לאינטרנט').wait_for()
                ctx.set_offline(False)
                reopened.wait_for_function('!!document.querySelector("form textarea") && !!csrf')
                assert reopened.locator('form textarea').input_value()=='טיוטה','unsent draft lost on offline reload'
                assert reopened.evaluate('sessionStorage.getItem("interruptedDraft")') is None
                # Chromium may report online again at pagehide despite a lost session.
                reopened.evaluate("csrf=''")
                reopened.reload()
                reopened.wait_for_function("!!csrf")
                assert reopened.locator('form textarea').input_value()=='טיוטה'
                assert reopened.evaluate('sessionStorage.getItem("interruptedDraft")') is None
                with p.db() as c:
                    assert c.execute('select count(*) from jobs').fetchone()==(1,)
                    c.execute("update jobs set state='done',reply='completed fixture'")
                reopened.evaluate('refresh()')
                reopened.locator('#completion').get_by_text('המשימה הושלמה',exact=False).wait_for()
                assert 'completed fixture' not in reopened.locator('#completion').inner_text()
                reopened.locator('#completion button').click()
                reopened.evaluate('refresh()')
                assert reopened.locator('#completion button').count()==0
                print('Interrupted tab recovered the draft without posting. Completion announced once.')

                assert not errors,errors
                print('Same-tab retry without unverified wake, offline draft, reconnect, csrf rotation and single enqueue passed')
            finally:browser.close();p.port_ok.clear();srv.shutdown()
if __name__=='__main__':exercise()
