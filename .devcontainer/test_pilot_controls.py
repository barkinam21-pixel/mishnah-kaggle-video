import shutil,tempfile,uuid,time,statistics,threading
from pathlib import Path
import pilot_chat as app
from playwright.sync_api import sync_playwright


def check_keyboard(browser,url):
    for width,height,theme in [(320,568,'dark'),(640,480,'light'),(1366,768,'light')]:
        page=browser.new_page(viewport=dict(width=width,height=height),reduced_motion='reduce')
        try:
            page.set_default_timeout(4000)
            page.goto(url)
            page.locator('#resume').wait_for()
            if theme=='light':page.locator('#theme').click()
            assert page.evaluate('document.documentElement.dataset.theme')==theme
            assert page.evaluate('document.getAnimations().length===0')
            if width==1366:
                page.locator('form textarea').evaluate("el=>el.style.height='35vh'")
            page.locator('#install').focus()
            for key in ('Tab','Shift+Tab'):
                for _ in range(16):
                    page.keyboard.press(key)
                    name,visible=page.evaluate("""()=>{
                        const el=document.activeElement,r=el.getBoundingClientRect()
                        const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)
                        return [el.id||el.textContent.slice(0,24),el.contains(hit)]
                    }""")
                    assert visible,(width,height,theme,key,name,'focused control obscured')
                    if name==('resume' if key=='Tab' else 'install'):break
                else:raise AssertionError((width,key,'unexpected tab order'))
            page.locator('#tasks').focus()
            page.keyboard.press('Enter')
            page.get_by_role('dialog',name='משימות').wait_for()
            page.keyboard.press('Escape')
            assert page.evaluate("document.activeElement.id==='tasks'")
        finally:
            page.close()
    print('Welcome keyboard access in both directions, dialog name and focus return passed')

with tempfile.TemporaryDirectory() as tmp:
    app.W=Path(tmp)
    app.DB=app.W/'demo.sqlite'
    app.host='127.0.0.1:8765'
    chat=str(uuid.uuid4())
    with app.db() as c:
        c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
        c.execute('create table pilot_phase(job integer primary key,label)')
        c.execute('create table notes(id integer primary key,note,active)')
        c.execute("insert into jobs values(1,?,'צור מצגת',?,'done')",(chat,'קבצים שנשמרו בפועל\ntips.pptx\nghost.pdf\nsunset.png\nnotes.wav'))
        c.execute("insert into jobs values(2,?,'כותרת בדיקה',NULL,'running')",(chat,))
        assert not app.pause_job(c,str(uuid.uuid4()),2)
    (app.W/chat).mkdir()
    app.media_tools().sunset().save(app.W/chat/'sunset.png')
    app.render(app.W/chat,dict(name='notes',format='wav',tones=[440,550]))
    (app.W/chat/'tips.pptx').write_bytes(b'demo')
    with app.db() as c:app.init_recovery(c)
    server=app.ThreadingHTTPServer(('127.0.0.1',8765),app.Handler)
    app.port_ok.set()  # private fixture on an ephemeral loopback port
    app.host='127.0.0.1:'+str(server.server_port)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=shutil.which('chromium'),)
        check_keyboard(browser,'http://'+app.host+'/#home')
        errors=[]
        page=browser.new_page(viewport={'width':360,'height':780})
        page.set_default_timeout(4000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://'+app.host+'/#home')
        page.locator('#formats button').first.click()
        assert 'PowerPoint' in page.locator('form textarea').input_value()
        page.locator('#resume').click()
        assert page.locator('a.download').first.get_attribute('download')=='tips.pptx'
        page.wait_for_function("document.querySelector('article .preview')?.naturalWidth===1600")
        assert page.locator('a.download').count()==3
        page.get_by_role('button',name='תצוגה מקדימה · notes.wav').click()
        page.wait_for_function("document.querySelector('audio')?.duration===0.5")
        page.get_by_text('עצירה אחרי הפעולה הנוכחית').click()
        page.get_by_text('הכנת המשך').wait_for()
        for w in [360,1280]:
            page.set_viewport_size({'width':w,'height':780})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        print('Browser fixture ms',page.evaluate('lastTiming'))
        from unittest.mock import patch
        with patch('pilot_quota.collect',return_value=dict(checked='2026-12-16T00:00:00Z',eligible=False,go=None,github=None)):
            page.click('#quota')
            page.get_by_text('פעולות מקומיות בלבד').wait_for()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.keyboard.press('Escape')
        page.click('#files')
        picker=page.locator('dialog input[type=file]')
        import docx,io
        word=docx.Document()
        word.add_paragraph('בדיקת מסמך בעברית')
        buff=io.BytesIO()
        word.save(buff)
        picker.set_input_files(dict(name='טיול קצר.docx',mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer=buff.getvalue()))
        page.wait_for_function('!document.querySelector("dialog").open')
        saved=app.referenced_input(page.locator('form textarea').input_value())
        assert saved and (app.W/chat/saved).read_text()=='בדיקת מסמך בעברית'
        page.locator('form textarea').fill('')
        page.click('#files')
        picker.set_input_files(app.W/chat/'sunset.png')
        page.get_by_text('התמונה נשמרה בקבצים.',exact=False).wait_for()
        photo=page.locator('dialog a[download^="photo-"]')
        with page.expect_download() as file:
            photo.click()
        from PIL import Image
        with Image.open(file.value.path()) as image:
            assert image.size==(768,432)
        assert not page.locator('form textarea').input_value()
        assert page.evaluate("""async()=> (await fetch('/import/png',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:'test'})).status""")==403
        print('DOCX text, normalized photo download, CSRF and separation from model draft passed')
        assert not errors,errors
        browser.close()
    app.port_ok.clear()
    server.shutdown()
    server.server_close()
    assert not app.active_job(2)
    assert app.arithmetic('כמה זה 1/3 + 2/3')=='1/3 + 2/3 = 1'
    assert app.arithmetic('2**9999') is None
    times=[]
    for i in range(3,24):
        with app.db() as c:c.execute("insert into jobs values(?,?,'חשב 21*3+17',NULL,'queued')",(i,chat))
        t=time.perf_counter()
        app.work(i)
        times.append((time.perf_counter()-t)*1000)
        with app.db() as c:assert c.execute('select reply from jobs where id=?',(i,)).fetchone()[0].endswith('= 80')
    print('New controls OK, local arithmetic median ms',round(statistics.median(times),2))
