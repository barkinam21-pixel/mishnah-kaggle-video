from unittest import TestCase
from unittest.mock import patch
import pilot_owner as o
import pilot_quota as q
from test_pilot_quota import report,NOW

class Owner(TestCase):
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
            self.assertEqual(o.screens(gh,go)['state'],'false')
            go.locator('button').evaluate("el=>el.setAttribute('aria-checked','true')")
            with self.assertRaises(RuntimeError):o.screens(gh,go)
            go.goto('https://opencode.ai.invalid/console/wrk_abc123/go')
            with self.assertRaises(RuntimeError):o.screens(gh,go)
            browser.close()
    def test_scope(self):
        for state in ('Shutdown','Starting','Unavailable'):
            with patch.object(q,'gh_json',return_value={'state':state}):
                with self.assertRaises(RuntimeError):o.available()
    def test_unknown_personal_budget(self):
        self.assertIsNone(o.budget_line(['Codespaces $0.00 spent $30.00 budget Usage blocked']))
        self.assertIsNone(o.budget_line(['Codespaces $0.00 Usage blocked','Codespaces $5.00 Alert only']))
