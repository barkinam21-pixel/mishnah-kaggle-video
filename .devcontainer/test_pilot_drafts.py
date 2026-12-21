"""Disposable Chromium, real local HTTP and SQLite, no owner account or provider."""
import json
import shutil
import sys
import unittest
from playwright.sync_api import sync_playwright
import test_pilot_receipt as fixture


class Drafts(unittest.TestCase):
    setUp = fixture.Receipts.setUp
    stop = fixture.Receipts.stop

    def test_lifecycle(self):
        opts = {'channel':'chrome'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'], **opts)
            try:
                for width in ([1366] if sys.platform=='win32' else [360,1366]):
                    ctx = browser.new_context(viewport={'width':width,'height':760},has_touch=width<500,is_mobile=width<500)
                    ctx.set_default_timeout(25000 if sys.platform=='win32' else 6000)
                    try:
                        self.visit(ctx,width,browser.version)
                    finally:
                        ctx.close()
            finally:
                browser.close()

    def visit(self,ctx,width,version):
        url='http://'+fixture.app.host+'/entry'
        tab=ctx.new_page()
        tab.goto(url)
        tab.wait_for_function('!!csrf && !!navigator.serviceWorker.controller')
        box=tab.locator('form textarea')
        original=tab.evaluate('chat')
        first=f'טיוטה פרטית אחת {width}'
        second=f'טיוטה פרטית שנייה {width}'
        box.fill(first)
        tab.locator('#new').click()
        tab.wait_for_function("id=>chat!==id && !!previous",arg=original)
        other=tab.evaluate('chat')
        box.fill(second)
        with self.subTest(width=width,case='draft reachable'):
            self.assertEqual(tab.locator(f'select option[value="{original}"]').count(),1)
        sibling=ctx.new_page()
        sibling.goto(url)
        sibling.wait_for_function('!!csrf')
        self.assertEqual(sibling.locator('form textarea').input_value(),'')
        sibling.locator('#new').click()
        sibling.wait_for_function('id=>chat!==id',arg=other)
        sibling_id=sibling.evaluate('chat')
        tab.bring_to_front()
        tab.reload()
        tab.wait_for_function('!!csrf')
        with self.subTest(width=width,case='online refresh with another chat open'):
            self.assertEqual(tab.evaluate('chat'),other)
            self.assertEqual(box.input_value(),second)
        self.assertEqual(sibling.evaluate('chat'),sibling_id)
        self.assertNotIn('טיוטה',tab.evaluate('JSON.stringify(localStorage)'))
        self.assertNotIn(first,tab.locator('select').inner_text())
        tab.locator('select').select_option(original)
        tab.wait_for_function('id=>chat===id && !!previous',arg=original)
        self.assertEqual(box.input_value(),first)
        revised=first+' ומעודכנת'
        box.fill(revised)
        tab.wait_for_function("v=>JSON.parse(sessionStorage.interruptedDraft||'{}').text===v",arg=revised)
        saved=tab.evaluate("JSON.parse(sessionStorage.interruptedDraft)")
        self.assertEqual(saved['other'],[[other,second]])
        self.assertNotIn(fixture.app.csrf,json.dumps(saved))
        # Simulate loss of all unload notifications. Recreate the document.
        tab.evaluate("""() => {
          for(const name of ['visibilitychange','freeze','pagehide'])
            window.addEventListener(name,e=>e.stopImmediatePropagation(),true)
        }""")
        tab.reload()
        tab.wait_for_function('!!csrf')
        self.assertEqual(box.input_value(),revised)
        ctx.set_offline(True)
        tab.locator('select').select_option(other)
        self.assertEqual(box.input_value(),second)
        tab.locator('select').select_option(original)
        self.assertEqual(box.input_value(),revised)
        ctx.set_offline(False)
        tab.wait_for_function("!!csrf && !!previous")
        self.assertEqual(self.posts,[])
        self.assertEqual(tab.evaluate('document.documentElement.scrollWidth<=innerWidth'),True)
        tab.locator('#send').click()
        tab.wait_for_function("!document.querySelector('form textarea').value && !document.querySelector('#send').disabled")
        tab.reload()
        tab.wait_for_function('!!csrf')
        self.assertEqual(box.input_value(),'')
        tab.locator('select').select_option(other)
        self.assertEqual(box.input_value(),second)
        self.assertEqual(self.posts,['/jobs'])
        box.fill('')
        tab.reload()
        tab.wait_for_function('!!csrf')
        self.assertEqual(box.input_value(),'')
        self.assertIsNone(tab.evaluate('sessionStorage.getItem("interruptedDraft")'))
        tab.add_init_script("""{
          const d="""+json.dumps(saved)+"""
          d.at=Date.now()-1800001
          sessionStorage.interruptedDraft=JSON.stringify(d)
          window.expiryFixture=true
        }""")
        tab.reload()
        tab.wait_for_function('!!csrf')
        self.assertEqual(box.input_value(),'')
        self.assertTrue(tab.evaluate('window.expiryFixture'))
        self.assertEqual(tab.evaluate('drafts.size'),0)
        self.assertEqual(tab.evaluate('chat'),other)
        self.assertIsNone(tab.evaluate('sessionStorage.getItem("interruptedDraft")'))
        self.assertEqual(self.posts,['/jobs'])
        self.posts.clear()
        print(json.dumps(dict(width=width,browser=version,platform=sys.platform,independent_tabs=2,
            drafts_restored=2,offline_switch=True,expired_rejected=True,manual_posts=1,automatic_posts=0)),flush=True)


if __name__=='__main__':
    unittest.main()
