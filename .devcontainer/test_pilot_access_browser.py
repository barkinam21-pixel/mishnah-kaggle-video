"""Real Chromium DOM fixtures; no GitHub, account, model or Codespace traffic."""
import argparse
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

OWNER = 'barkinam21-pixel'
SPACE = 'fluffy-disco-xr9x5v466q99h9qw'
BASE = 'https://github.com'
BUDGET = '/settings/billing/budgets'
USAGE = '/settings/billing/usage'
CS = '/codespaces'
ROW = f'Account {OWNER} \u00b7 Codespaces $0.00 / $0.00 spent 100% Usage blocked'


def cases(period):
    row = f'<div role="row">{ROW}</div>'
    table = ('<div aria-label="Usage breakdown table (scrollable)">'
             'Codespaces compute 4-core<br>1 hr<br>$1<br>$1<br>$0<br>'
             'Codespaces storage<br>1 GB-month<br>$1<br>$1<br>$0</div>')
    usage = f'<p>Timeframe: Current month</p><p>Group by: SKUs</p><p>{period}</p>'
    card = (f'<section><a href="{BASE}/codespaces/{SPACE}">Workspace</a>'
            f'<a href="/{OWNER}/mishnah-kaggle-video">Repo</a>'
            '<div>4-core</div><div>Stopped</div></section>')
    yield 'visible budget', BUDGET, row, 'blocked'
    yield 'hidden budget', BUDGET, f'<div hidden>{row}</div>', 'pending'
    yield 'transparent budget', BUDGET, f'<div style="opacity:0">{row}</div>', 'pending'
    yield 'aria-hidden budget', BUDGET, f'<div aria-hidden="true">{row}</div>', 'pending'
    yield 'duplicate budget', BUDGET, row+f'<div hidden>{row}</div>', 'pending'
    yield 'visible usage', USAGE, usage+table, 'allowance'
    yield 'hidden usage', USAGE, usage+f'<div hidden>{table}</div>', 'pending'
    yield 'transparent usage', USAGE, usage+f'<div style="opacity:0">{table}</div>', 'pending'
    yield 'duplicate usage', USAGE, usage+table+f'<div hidden>{table}</div>', 'pending'
    yield 'visible stopped', CS, card, 'stopped'
    yield 'hidden codespace link', CS, card.replace(f'<a href="{BASE}/codespaces/', f'<a hidden href="{BASE}/codespaces/'), 'pending'
    yield 'hidden repository link', CS, card.replace(f'<a href="/{OWNER}/', f'<a hidden href="/{OWNER}/'), 'pending'
    yield 'duplicate codespace link', CS, card+f'<div hidden>{card}</div>', 'pending'
    yield 'active codespace', CS, card.replace('Stopped','Active'), 'active'


def run(source, executable=None):
    script = Path(source).read_text(encoding='utf-8')
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable)
        print('Chromium', browser.version)
        page = browser.new_page()
        # No navigation; real DOM with a synthetic location passed to the classifier.
        page.route('**/*', lambda r: r.abort())
        period = page.evaluate('''() => {const n=new Date(), m=n.toLocaleDateString('en-US',{month:'short',timeZone:'UTC'});return `Usage for ${m} 1 - ${m} ${new Date(Date.UTC(n.getUTCFullYear(),n.getUTCMonth()+1,0)).getUTCDate()}, ${n.getUTCFullYear()}.`}''')
        results = []
        for name, path, body, expected in cases(period):
            page.set_content(f'<meta name="user-login" content="{OWNER}"><main>{body}</main>')
            actual = page.evaluate("""({script,path,origin}) => new Function('location','module',script+'\\nreturn classify();')({origin,pathname:path},{exports:{}})""", dict(script=script,path=path,origin=BASE))
            results.append(actual == expected)
            print(('PASS' if results[-1] else 'FAIL'), name, actual, 'expected', expected)
        browser.close()
    print(f'{sum(results)}/{len(results)} real DOM fixtures')
    return all(results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', default=str(Path(__file__).parent/'test_fixtures/legacy_access/access.js'))
    parser.add_argument('--executable', default=shutil.which('chromium'))
    args = parser.parse_args()
    raise SystemExit(not run(args.source, args.executable))
