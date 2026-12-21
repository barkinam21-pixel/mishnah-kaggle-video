"""Real Chromium at two widths, a process restart and anonymous local transport checks."""
import csv, io, pathlib, shutil, subprocess, sys, tempfile, urllib.request, urllib.error
from playwright.sync_api import sync_playwright

def test():
    with tempfile.TemporaryDirectory() as home, sync_playwright() as pw:
        def start():
            proc=subprocess.Popen([sys.executable,'-B','-c',
              "import demand_pilot as d,sys;d.serve('',d.Path(sys.argv[1]),loopback=True)",home],
              stdout=subprocess.PIPE,text=True)
            return proc,proc.stdout.readline().strip()
        browser=pw.chromium.launch(executable_path=shutil.which('chromium'))
        for width in (360,1366):
            proc,url=start()
            try:
                for path,headers in [('/history',{}),('/',{'Host':'unexpected.test'}),('/run',{'Origin':'https://wrong.test','X-Hermes-Demo':'1','Sec-Fetch-Site':'same-origin'})]:
                    try:
                        urllib.request.urlopen(urllib.request.Request(url+path,method='POST' if path=='/run' else 'GET',headers=headers))
                    except urllib.error.HTTPError as exc:
                        assert exc.code==403
                    else:raise AssertionError(path)
                ctx=browser.new_context(viewport={'width':width,'height':810},color_scheme='dark' if width==360 else 'light')
                page=ctx.new_page()
                page.set_default_timeout(5000)
                requests=[]
                page.on('request',lambda r:requests.append(r.method))
                page.goto(url)
                if width==360:
                    page.locator('#run').click()
                page.locator('#report').wait_for()
                assert page.locator('article').count()==3 and '648' in page.locator('#thread').inner_text()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                with page.expect_download() as download:
                    page.locator('#report').click()
                data=download.value.path().read_bytes().decode('utf-8-sig')
                assert len(list(csv.reader(io.StringIO(data))))==4 and '648' in data and 'אופק' in data
                assert len(ctx.pages)==1 and requests.count('POST')==(1 if width==360 else 0)
                if len(sys.argv)>1:
                    page.screenshot(path=str(pathlib.Path(sys.argv[1])/f'demand-{width}.png'),full_page=True)
                    (pathlib.Path(sys.argv[1])/'Hermes-demo.csv').write_bytes(data.encode('utf-8-sig'))
                print(width,requests,'Hebrew CSV reopened, three jobs, one tab')
                ctx.close()
            finally:
                proc.terminate()
                proc.wait(timeout=4)
        browser.close()

if __name__=='__main__':test()
