"""Packaged JS in disposable Chromium with a simulated tabs API. No account or live requests."""
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile
from playwright.sync_api import sync_playwright
from pack_pilot_access import build

HOST = 'fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev'
TEST = 'hermes.invalid'
URL = 'https://'+TEST


def run(home,pw):
    archive = home/'access.zip'
    build(archive)
    with ZipFile(archive) as z:
        for family in ('Edge','Firefox'):
            root = home/family
            root.mkdir()
            assert sorted(n for n in z.namelist() if n.startswith(family+'/')) == [
                family+'/manifest.json',family+'/open.js']
            for part in ('manifest.json','open.js'):
                text = z.read(family+'/'+part).decode()
                if part=='manifest.json':
                    manifest = json.loads(text)
                    assert manifest['host_permissions']==['https://'+HOST+'/*']
                    assert not any(manifest.get(k) for k in ('permissions','optional_permissions',
                        'optional_host_permissions','content_scripts','web_accessible_resources'))
                else:
                    assert HOST in text and 'github.com' not in text
                # Even if interception fails, this temporary copy has no production destination.
                (root/part).write_text(text.replace(HOST,TEST))
    browser = pw.chromium.launch(executable_path=shutil.which('chromium'),
        args=['--host-resolver-rules=MAP * ~NOTFOUND'])
    ctx = browser.new_context()
    attempts = []
    def route(r):
        request = r.request
        attempts.append((request.method,request.url))
        if request.url == URL+'/entry':
            return r.fulfill(content_type='text/html',body="<script>location.replace('https://login.invalid/sign-in')</script>")
        if request.url == 'https://login.invalid/sign-in':
            return r.fulfill(content_type='text/html',body="<script>location.replace('https://hermes.invalid/home')</script>")
        if request.url == URL+'/home':
            return r.fulfill(content_type='text/html',body='<html lang="he" dir="rtl"><textarea></textarea></html>')
        return r.abort()
    try:
        ctx.route('**/*', route)
        first = ctx.new_page()
        # The managed browser does not permit loading unpacked extensions.
        # Supply just the three tab operations and register the real action handler.
        first.evaluate("""source => {
          let tab
          window.focusCount=0
          window.browser={action:{onClicked:{addListener:fn=>window.clickAction=fn}},
            tabs:{
              async create(opts){
                if (!opts.active || opts.url!=='https://hermes.invalid/entry') throw Error('unexpected destination')
                tab=window.open(opts.url)
              },
              async query(opts){
                if (!opts.currentWindow || opts.url!=='https://hermes.invalid/*') throw Error('query scope')
                return tab&&!tab.closed?[{id:1,url:'https://hermes.invalid/home'}]:[]
              },
              async update(id,opts){
                if (id!==1 || !opts.active || opts.url) throw Error('unexpected mutation')
                window.focusCount++
                tab.focus()
              }
            }}
          new Function(source)()
        }""",(home/'Edge'/'open.js').read_text())
        with ctx.expect_page(timeout=8000) as opened:
            first.evaluate('() => Promise.all([clickAction(), clickAction()])')
        page = opened.value
        page.wait_for_url(URL+'/home',timeout=7000)
        draft = 'נמשיך מאותה שיחה'
        page.locator('textarea').fill(draft)
        first.bring_to_front()
        first.evaluate('() => clickAction()')
        assert first.evaluate("focusCount")==1
        assert page.locator('textarea').input_value()==draft
        assert len(ctx.pages)==2 and first.url=='about:blank'
        assert attempts==[('GET',URL+'/entry'),('GET','https://login.invalid/sign-in'),('GET',URL+'/home')], attempts
        print('Chromium',browser.version,'mock extension API,','one app tab, one simulated login, one home, intact draft')
        page.close()
        first.wait_for_timeout(100)
        with ctx.expect_page(timeout=8000) as next_page:
            first.evaluate('() => clickAction()')
        next_page.value.wait_for_url(URL+'/home',timeout=7000)
        assert len(ctx.pages)==2 and attempts[3:]==attempts[:3]
        print('Reopened after close. No portal, billing, start, or model traffic.')
    finally:
        browser.close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        run(Path(directory),playwright)
