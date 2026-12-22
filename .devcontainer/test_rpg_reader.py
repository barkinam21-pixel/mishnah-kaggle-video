"""Real browser with original miniature MV/MZ data only. No game scripts or network."""
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import pilot_game as g


def cmd(code,args=None,indent=0):
    return {'code':code,'indent':indent,'parameters':args or []}


def event(name,pages):
    return {'id':1,'name':name,'x':4,'y':6,'pages':[
        {'conditions':cond,'trigger':0,'list':commands+[cmd(0)]} for cond,commands in pages]}


def sample(version='MZ'):
    system={'gameTitle':'אור בעמק','startMapId':1,'partyMembers':[1],'switches':['','אישור'],'variables':['','מטבעות']}
    if version=='MZ':system['advanced']={'screenWidth':816}
    maps=['הכיכר','המערה','המגדל']
    chest=event('תיבה',[({},[cmd(117,[1]),cmd(123,['A',0])]),
                         ({'selfSwitchValid':True,'selfSwitchCh':'A'},[cmd(401,['ריקה'])])])
    gate=event('שומר',[({},[cmd(401,['נדרש מפתח הירח'])]),
        ({'itemValid':True,'itemId':1},[cmd(102,[['לברוח','להראות מפתח'],-1,0,2,0]),
            cmd(402,[0,'לברוח']),cmd(401,['ברחת'],1),cmd(0,[],1),
            cmd(402,[1,'להראות מפתח']),cmd(121,[1,1,0],1),cmd(201,[0,2,2,3,2,0],1),cmd(0,[],1),cmd(404)])])
    gate['id']=2
    door=event('מעלית',[({'switch1Valid':True,'switch1Id':1},[
        cmd(111,[1,1,0,2,1]),cmd(201,[0,3,2,3,2,0],1),cmd(0,[],1),
        cmd(411),cmd(401,['צריך שני מטבעות'],1),cmd(0,[],1),cmd(412)])])
    data={'System.json':system,'MapInfos.json':[None]+[{'id':i,'name':n} for i,n in enumerate(maps,1)],
          'Items.json':[None,{'id':1,'name':'מפתח הירח','description':'כסף'}],
          'CommonEvents.json':[None,{'id':1,'name':'אוצר','trigger':0,
              'list':[cmd(126,[1,0,0,1]),cmd(122,[1,1,1,0,2]),cmd(0)]}]}
    for i,events in enumerate(([chest,gate],[door],[]),1):
        data[f'Map{i:03}.json']={'events':[None,*events],'width':12,'height':12,'displayName':maps[i-1]}
    return data


def write_data(folder,data):
    folder.mkdir(parents=True,exist_ok=True)
    for name,body in data.items():
        (folder/name).write_text(json.dumps(body,ensure_ascii=False),encoding='utf-8')


def launch(pw):
    options={'channel':'chrome'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
    return pw.chromium.launch(**options)


class Reader(unittest.TestCase):
    def address(self,path):
        if sys.platform=='win32':return path.as_uri()
        class Local(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path!='/':return self.send_error(404)
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(path.read_bytes())
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Local)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        return 'http://127.0.0.1:%s/'%server.server_port

    def test_browser(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            root=Path(tmp)
            page_file=root/'reader.html'
            page_file.write_text(g.RPG_READER,encoding='utf-8')
            url=self.address(page_file)
            browser=launch(pw)
            try:
                for version,width in [('MV',360),('MZ',1366)]:
                    folder=root/version/('www/data' if version=='MV' else 'data')
                    write_data(folder,sample(version))
                    page=browser.new_page(viewport={'width':width,'height':810})
                    page.set_default_timeout(4500)
                    requests=[]
                    page.on('request',lambda r:requests.append(r.url))
                    page.on('pageerror',lambda err:print(err))
                    page.goto(url)
                    page.locator('#folder').set_input_files(str(folder))
                    page.locator('#summary').filter(has_text='3 מפות').wait_for()
                    self.assertIn(version,page.locator('#summary').inner_text())
                    def ask(question):
                        page.locator('#query').fill(question)
                        page.locator('#query').press('Enter')
                        page.locator('#ask:enabled').wait_for()
                        return page.locator('#answer').inner_text()
                    route=ask('איך מגיעים למגדל?')
                    for phrase in ('תיבה','מפתח הירח','להראות מפתח','מעלית','Map001','Map002','אוצר'):
                        self.assertIn(phrase,route)
                    self.assertNotIn('לברוח',route)
                    self.assertIn('תיבה',ask('איפה משיגים את מפתח הירח?'))
                    self.assertIn('שומר',ask('איך מפעילים את אישור?'))
                    hint=ask('רמז למגדל')
                    self.assertIn('תיבה',hint)
                    self.assertNotIn('מעלית',hint)
                    self.assertIn('שומר',ask('מה הצעד הבא?'))
                    self.assertIn('להראות מפתח',ask('למה?'))
                    self.assertIn('מעלית',ask('next'))
                    self.assertIn('מעלית',ask('מסלול מלא'))
                    self.assertIn('שומר',ask('חפש נדרש מפתח'))
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    with page.expect_download() as file:page.locator('#save').click()
                    self.assertIn('נדרש מפתח',file.value.path().read_text(encoding='utf-8-sig'))
                    self.assertEqual(requests,[url])
                    page.close()
            finally:browser.close()


    def test_automatic_entry(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
            root=Path(tmp)
            src=root/'reader.html'
            src.write_text(g.RPG_READER,encoding='utf-8')
            browser=launch(pw)
            try:
                page=browser.new_page()
                page.set_default_timeout(4000)
                page.goto(self.address(src))
                data=sample('MV')
                intro=event('פתיחה',[({},[cmd(135,[1]),cmd(221),cmd(201,[0,2,3,4,0,0])])])
                intro['pages'][0]['trigger']=3
                intro['id']=3
                data['Map001.json']['events'].append(intro)
                for plugin in (False,True):
                    if plugin:
                        page.locator('#reset').click()
                        intro['pages'][0]['list'][:0]=[cmd(357,['PLUGIN','command','label',{}]),cmd(117,[1])]
                        data['CommonEvents.json'][1]['list']=[cmd(126,[1,0,0,1])]*100+[cmd(0)]
                    write_data(root/'data',data)
                    page.locator('#folder').set_input_files(str(root/'data'))
                    page.locator('#workspace').wait_for()
                    def ask(q):
                        page.locator('#query').fill(q)
                        page.locator('#query').press('Enter')
                        return page.locator('#heading').inner_text()+' '+page.locator('#answer').inner_text()
                    route=ask('Map002')
                    self.assertIn('פתיחה',route)
                    self.assertIn('אוטומטי',route)
                    if plugin:
                        self.assertIn('לא הוכרע',route)
                        self.assertIn('תוסף',route)
                    else:
                        self.assertIn('מסלול מוצע',route)
                        self.assertNotIn('שומר',route)
                    self.assertIn('לא הוכרע',ask('Map003'))
                    flow=ask('עלילה')
                    if plugin:self.assertIn('פקודה 5 · מעבר',flow)
                    for text in ('Map001','Map002','פתיחה','אוטומטי','סדר'):self.assertIn(text,flow)
            finally:browser.close()

    def test_ambiguity_and_blockers(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
            root=Path(tmp)
            src=root/'reader.html'
            src.write_text(g.RPG_READER,encoding='utf-8')
            browser=launch(pw)
            try:
                page=browser.new_page()
                page.set_default_timeout(3500)
                page.goto(self.address(src))
                def load(data):
                    if page.locator('#reset').is_visible():page.locator('#reset').click()
                    write_data(root/'data',data)
                    page.locator('#files').set_input_files([str(p) for p in (root/'data').glob('*.json')])
                    page.locator('#workspace').wait_for()
                def ask(query):
                    page.locator('#query').fill(query)
                    page.locator('#ask').click()
                    return page.locator('#heading').inner_text()+' '+page.locator('#answer').inner_text()
                data=sample()
                data['CommonEvents.json'][1]['list'][1]['parameters'][-1]=1
                load(data)
                answer=ask('איך מגיעים מהכיכר למגדל')
                for text in ('לא הוכרע','מעלית','מטבעות ≥ 2','Map002'):self.assertIn(text,answer)
                self.assertNotIn('מסלול מוצע',answer)
                data=sample()
                data['CommonEvents.json'][1]['list'].insert(0,cmd(355,['window.unsafe=true']))
                data['Map001.json']['events'][1]['name']='<img src=x onerror=window.unsafe=true>'
                load(data)
                self.assertIn('לא הוכרע',ask('Map003'))
                self.assertIn('סקריפט',page.locator('#answer').inner_text())
                self.assertIn('<img',ask('חפש unsafe'))
                self.assertEqual(page.locator('img').count(),0)
                self.assertFalse(page.evaluate('!!window.unsafe'))
                data=sample()
                data['CommonEvents.json'][1]['list'].insert(0,cmd(117,[1]))
                load(data)
                self.assertIn('לא הוכרע',ask('Map003'))
                data=sample()
                data['Map002.json']['displayName']='המגדל'
                load(data)
                self.assertIn('כמה מפות',ask('למגדל'))
                self.assertIn('מעלית',ask('from Map001 to Map003'))
                self.assertIn('לא הוכרע',ask('from Map002 to Map003'))
                self.assertIn('אישור',page.locator('#answer').inner_text())
            finally:browser.close()

    @unittest.skipIf(sys.platform=='win32','Local chat fixture uses the Linux build')
    def test_in_chat(self):
        from test_pilot_receipt import Receipts,app
        from playwright.sync_api import sync_playwright
        harness=Receipts('test_boundary')
        self.addCleanup(harness.doCleanups)
        harness.setUp()
        with sync_playwright() as pw:
            browser=launch(pw)
            try:
                page=browser.new_page(viewport={'width':360,'height':800})
                page.set_default_timeout(4000)
                page.goto('http://'+app.host+'/entry')
                page.wait_for_function('!!csrf')
                self.assertEqual(page.evaluate("fetch('/rpg-reader').then(r=>r.status)"),403)
                page.locator('#files').click()
                page.get_by_role('button',name='מדריך משחקים',exact=False).click()
                frame=page.frame_locator('#rpgSlot iframe')
                frame.locator('#demo').click()
                self.assertIn('תיבה',frame.locator('#answer').inner_text())
                self.assertTrue(frame.locator('html').evaluate("el=>el.scrollWidth<=innerWidth"))
                self.assertTrue(frame.locator('html').evaluate("el=>{try{return !parent.document}catch{return true}}"))
                self.assertTrue(page.evaluate("document.querySelector('dialog').scrollWidth<=innerWidth"))
                page.locator('#close').click()
                page.locator('textarea').first.fill('/rpg רמז למגדל')
                page.locator('#send').click()
                frame.locator('#answer').filter(has_text='תיבה').wait_for()
                self.assertNotIn('מעלית',frame.locator('#answer').inner_text())
                self.assertEqual(harness.posts,[])
                page.locator('#close').click()
                page.locator('#new').click()
                self.assertEqual(page.locator('#rpgSlot iframe').count(),0)
            finally:browser.close()

if __name__=='__main__':unittest.main()
