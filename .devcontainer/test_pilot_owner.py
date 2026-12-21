from unittest import TestCase
from unittest.mock import patch
import pilot_owner as o
import pilot_quota as q
from test_pilot_quota import report,NOW

class OwnerBrowser(TestCase):
    def test_dashboard(self):
        from playwright.sync_api import sync_playwright
        import shutil
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which('chromium'))
            gh,go=browser.new_page(),browser.new_page()
            gh.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<meta name="user-login" content="'+q.OWNER+'"><table><tr><td>Codespaces</td><td>$0.00</td><td>Usage blocked</td></tr></table>'))
            go.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<button role="switch" aria-label="Use balance" aria-checked="false">Use balance</button>'))
            gh.goto(o.BUDGETS)
            go.goto('https://opencode.ai/console/wrk_abc123/go')
            go.locator('body').evaluate('''body=>body.insertAdjacentHTML("beforeend",
                '<section aria-label="Go usage limits"><p>Weekly</p><p>18% used</p>'+
                '<p>Monthly</p><p>99% used</p><p>5-hour window</p><p>0% used</p></section>')''')
            self.assertEqual(o.metered_screens(gh,go)['state'],'false')
            go.locator('section p').first.evaluate("el=>el.textContent='Monthly'")
            with self.assertRaises(RuntimeError):o.metered_screens(gh,go)
            go.locator('section p').first.evaluate("el=>el.textContent='Weekly'")
            go.locator('section p').last.evaluate("el=>el.textContent='100% used'")
            with self.assertRaises(RuntimeError):o.metered_screens(gh,go)
            go.locator('section p').last.evaluate("el=>el.textContent='0% used'")
            go.locator('button').evaluate("el=>el.setAttribute('aria-checked','true')")
            with self.assertRaises(RuntimeError):o.metered_screens(gh,go)
            go.goto('https://opencode.ai.invalid/console/wrk_abc123/go')
            with self.assertRaises(RuntimeError):o.metered_screens(gh,go)
            browser.close()

class Owner(TestCase):
    def test_fallback_switches(self):
        from types import SimpleNamespace
        class Locator:
            def __init__(self, states): self.states=states
            def count(self): return len(self.states)
            def is_visible(self): return self.states[0][0]
            def get_attribute(self,*args,**kwargs): return self.states[0][1]
        gh=SimpleNamespace(url=o.BUDGETS,
            locator=lambda *args: Locator([(True,q.OWNER)]),
            get_by_role=lambda *args: SimpleNamespace(all_inner_texts=lambda:['Codespaces $0.00 Usage blocked']))
        off=(True,'false'); on=(True,'true'); unknown=(True,None); hidden=(False,'false')
        cases=[([off],[],True),([],[off],True),([off],[off],True),
            ([off],[on],False),([off],[unknown],False),([off],[off,off],False),
            ([off,off],[off],False),([off],[hidden],False),([],[],False),
            ([on],[off],False),([hidden],[off],False)]
        for first,second,expected in cases:
            with self.subTest(first=first,second=second):
                states={'Use balance':first,'Extra usage':second}
                go=SimpleNamespace(url='https://opencode.ai/console/wrk_abc123/go',
                    get_by_role=lambda role,name,exact: Locator(states[name]))
                if expected:self.assertEqual(o.screens(gh,go)['state'],'false')
                else:
                    with self.assertRaises(RuntimeError):o.metered_screens(gh,go)
    def test_scope(self):
        for state in ('Shutdown','Starting','Unavailable'):
            with patch.object(q,'gh_json',return_value={'state':state}):
                with self.assertRaises(RuntimeError):o.available()
    def test_unknown_personal_budget(self):
        self.assertIsNone(o.budget_line(['Codespaces $0.00 spent $30.00 budget Usage blocked']))
        self.assertIsNone(o.budget_line(['Codespaces $0.00 Usage blocked','Codespaces $5.00 Alert only']))
