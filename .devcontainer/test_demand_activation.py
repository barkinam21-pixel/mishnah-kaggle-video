"""Isolated Linux lab. Requires Chromium, Playwright and systemd-socket-activate."""
import csv
from contextlib import closing
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def wait_until(predicate):
    end = time.monotonic() + 10
    while not predicate():
        if time.monotonic() >= end:
            raise AssertionError('Activation timeout')
        time.sleep(.15)


def exercise(home, dest, pw):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    host = f'127.0.0.1:{port}'
    url = 'http://' + host + '/'
    ident = {'manifestId': url}
    log = home/'listener.log'
    data = home/'demo'
    data.mkdir(mode=0o700)
    start = [sys.executable, '-ISB', str(HERE/'demand_socket.py')]
    env = {'HOME': str(data), 'LANG': 'C.UTF-8'}
    invalid = subprocess.run(start, cwd=data, env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=4)
    assert invalid.returncode and b'loopback' in invalid.stderr
    with log.open('wb') as out:
        listener = subprocess.Popen(['systemd-socket-activate', '--inetd', '--accept',
            '--listen='+host, '--setenv=HOME='+str(data), *start],
            cwd=data, env=env, start_new_session=True, stdin=subprocess.DEVNULL, stdout=out, stderr=out)

    def quiet():
        assert listener.poll() is None, log.read_text()
        members = subprocess.check_output(['ps','-e','-o','sid=,pid='], text=True)
        return [int(pid) for sid,pid in map(str.split,members.splitlines())
                if int(sid)==listener.pid] == [listener.pid]

    def check(method, path, headers):
        with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            assert response.status == 403 and not response.read()

    def browser():
        return pw.chromium.launch_persistent_context(str(home/'profile'),
            executable_path=shutil.which('chromium'), locale='he-IL', no_viewport=True,
            args=['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
            env=dict(HOME=str(home), PATH=os.environ['PATH'], LANG='C.UTF-8',
                TMPDIR=str(home), XDG_CONFIG_HOME=str(home/'config'),
                XDG_CACHE_HOME=str(home/'cache'), XDG_DATA_HOME=str(home/'share')))

    def receipt(page):
        page.locator('#report').wait_for(timeout=9000)
        assert page.locator('article').count() == 3
        assert '648' in page.locator('#thread').inner_text()
        with page.expect_download(timeout=8000) as download:
            page.locator('#report').click()
        blob = download.value.path().read_bytes()
        rows = list(csv.reader(io.StringIO(blob.decode('utf-8-sig'))))
        assert len(rows) == 4 and '648' in rows[2][1] and 'אופק' in rows[3][1]
        return blob

    try:
        wait_until(lambda: 'Listening' in log.read_text() or listener.poll() is not None)
        assert quiet()
        check('GET', '/', {'Host': 'wrong.test'})
        check('GET', '/history', {})
        check('POST', '/run', {'Origin':'https://wrong.test', 'X-Hermes-Demo':'1',
                               'Sec-Fetch-Site':'same-origin'})
        assert not list(data.iterdir())
        for directory in ('share/applications','config','Desktop'):
            (home/directory).mkdir(parents=True, exist_ok=True)
        ctx = browser()
        try:
            page = ctx.pages[0]
            page.goto(url)
            page.locator('#run').click(timeout=9000)
            saved = receipt(page)
            tab = ctx.new_cdp_session(page)
            tab.send('Page.enable')
            errors = tab.send('Page.getInstallabilityErrors')['installabilityErrors']
            assert not errors, errors
            cdp = ctx.browser.new_browser_cdp_session()
            cdp.send('PWA.install', dict(**ident, installUrlOrBundleUrl=url))
            cdp.send('PWA.changeAppUserSettings', dict(**ident, displayMode='standalone'))
            page.goto("about:blank")
            print(json.dumps(dict(chromium=ctx.browser.version, rejected_requests=3,
                install_errors=errors, csv_sha256=hashlib.sha256(saved).hexdigest())), flush=True)
        finally:
            ctx.close()
        for idle in (0,30):
            wait_until(quiet)
            offset = log.stat().st_size
            time.sleep(idle)
            assert quiet() and offset == log.stat().st_size
            ctx = browser()
            seen = []
            ctx.on('request', lambda r: seen.append((r.method,r.url,r.is_navigation_request())))
            try:
                cdp = ctx.browser.new_browser_cdp_session()
                assert quiet() and offset == log.stat().st_size
                t = time.perf_counter()
                with ctx.expect_page(timeout=9000) as opened:
                    cdp.send('PWA.launch', ident)
                page = opened.value
                page.locator('#report').wait_for(timeout=9000)
                elapsed = round((time.perf_counter()-t)*1000)
                assert page.evaluate("matchMedia('(display-mode: standalone)').matches")
                assert page.url == url and receipt(page) == saved
                assert [r for r in ctx.pages if r.url!='about:blank'] == [page]
                assert page.evaluate("performance.getEntriesByType('navigation').map(n=>n.redirectCount)")==[0]
                events = log.read_bytes()[offset:]
                assert events.count(b'Demo document request') == 1
                assert b'Demo submit attempt' not in events
                assert all(method=='GET' and target.startswith(url) for method,target,_ in seen),seen
                assert offset < log.stat().st_size
                if idle:
                    if dest:
                        page.screenshot(path=dest/'activation.png', full_page=True)
                        (dest/'Hermes-demo.csv').write_bytes(saved)
                page.close()
                if idle:
                    cdp.send('PWA.uninstall', ident)
            finally:
                ctx.close()
            wait_until(quiet)
            print(json.dumps(dict(idle_seconds=idle, children_before=0, children_after=0,
                pwa_standalone=True, same_url=True, app_windows=1, resends=0,
                csv_identical=True, launch_to_results_ms=elapsed)),flush=True)
        activity = log.read_text()
        assert activity.count('Demo submit attempt') == 2  # denied origin and initial batch
        assert 'Traceback' not in activity
        with sqlite3.connect(data/'demo.sqlite') as db:
            assert db.execute('select state,count(*) from jobs group by state').fetchall()==[('done',3)]
            assert db.execute('select count(*) from notes').fetchone()==(1,)
            print(json.dumps(dict(done=3,notes=1,uninstalled=True)))
    finally:
        listener.terminate()
        listener.wait(timeout=5)
        if dest:
            shutil.copyfile(log, dest/'listener.log')


if __name__=='__main__':
    dest = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp, sync_playwright() as pw:
        exercise(Path(tmp), dest, pw)
