"""Owner desktop launcher. No listener, background service, token store or deployment."""
import os, sys, time, re, shutil, math, subprocess, json, calendar, base64, hashlib
from pathlib import Path
from urllib.parse import urlsplit
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_owner as owner
import pilot_quota as q
from pilot_switch import require

ENDPOINT='user/codespaces/'+q.SPACE
USAGE='https://github.com/settings/billing/usage'
BRANCH='hermes-lab-ad71824'
def identity(data):
    require(data.get('name')==q.SPACE and data.get('owner',{}).get('login')==q.OWNER
        and data.get('repository',{}).get('full_name')==q.REPO,'Wrong Codespace')
    owner.require_payer(data)
    return data.get('state')

def wake(api,check,post,sleep=time.sleep):
    data=api()
    state=identity(data)
    if state=='Available':return
    if state=='Shutdown':
        cpu=(data.get('machine') or {}).get('cpus')
        idle=data.get('idle_timeout_minutes')
        require(cpu in (2,4) and type(idle)==int and 1<=idle<=30,'Check machine and idle limit')
        balance=check()
        require(all(math.isfinite(x) for x in balance.values()) and
            balance['core_hours']>cpu*(idle+5)/60 and balance['gb_month']>0.1,'Insufficient reserve')
        post()  # once, never replay a possibly successful start
    else:require(state in ('Starting','Provisioning','Awaiting'),'Unknown or unavailable state')
    for delay in (2,3,5,7,8,10,10,10,12,12,12,12):
        sleep(delay)
        state=identity(api())
        if state=='Available':return
        require(state in ('Starting','Provisioning','Awaiting','Shutdown'),'Unexpected transition')
    raise RuntimeError('Start pending. No duplicate start sent.')

def cli(*args):
    env={k:v for k,v in os.environ.items() if k not in ('OPENCODE_GO_API_KEY','GH_DEBUG')}
    env.update(GH_HOST='github.com',GH_PROMPT_DISABLED='1')
    return subprocess.check_output(['gh',*args],env=env,stderr=subprocess.DEVNULL,timeout=30)

def start():
    # wake() calls this only once, after the owner browser verified the $0 budget,
    # all Go windows and the current allowance, and GitHub CLI verified identity.
    # The server now binds before privacy verification and serves 503 until port
    # 8765 is private, so a cold start can recover without manual terminal work.
    cli('api','-X','POST',ENDPOINT+'/start')

def verify_owner(budget,go,usage,now=None):
    """Fail closed unless official auth, payer, $0 block and free allowance hold."""
    require(q.gh_json('user')['login']==q.OWNER,'Wrong GitHub CLI account')
    data=q.gh_json(ENDPOINT)
    require(data.get('name')==q.SPACE and data.get('owner',{}).get('login')==q.OWNER
        and data.get('repository',{}).get('full_name')==q.REPO,'Wrong Codespace')
    owner.require_payer(data)
    record=refresh(budget,go,usage)
    balance=q.remaining(record['report'],now or q.utc())
    require(all(math.isfinite(x) for x in balance.values()) and min(balance.values())>0,
        'No included compute or storage left')
    return data.get('state'),record,balance

def branch_release(gh_json=None):
    """Return the exact branch commit and expected pilot_chat.py SHA-256."""
    gh_json=gh_json or q.gh_json
    ref=gh_json('repos/'+q.REPO+'/git/ref/heads/'+BRANCH)['object']['sha']
    require(re.fullmatch('[a-f0-9]{40}',ref or ''),'Branch ref unavailable')
    blob=gh_json('repos/'+q.REPO+'/contents/.devcontainer/pilot_chat.py?ref='+ref)
    require(blob.get('path')=='.devcontainer/pilot_chat.py' and blob.get('encoding')=='base64','Release file unavailable')
    data=base64.b64decode(blob['content'])
    return ref,hashlib.sha256(data).hexdigest()

def deploy_command():
    return ('cd /workspaces/mishnah-kaggle-video && git pull --ff-only origin '+BRANCH+
        ' && python3 .devcontainer/deploy_pilot.py --ref "$(git rev-parse HEAD)" && bash .devcontainer/pilot-start.sh')

def wait_ready(page,ref,sha,timeout=90,interval=2,sleep=time.sleep):
    """Poll /ready until the expected exact release answers 200 true."""
    end=time.monotonic()+timeout
    while True:
        try:
            res=page.goto(owner.BASE+'/ready',timeout=15000)
            if (res and res.status==200 and res.headers.get('x-hermes-release')==ref
                    and res.headers.get('x-hermes-sha256')==sha
                    and page.locator('body').inner_text(timeout=3000).strip()=='true'):
                return True
        except Exception:
            pass
        if time.monotonic()>=end:return False
        sleep(min(interval,max(0,end-time.monotonic())))

def deploy_in_web_terminal(context,check_page,ref,sha,sleep=time.sleep):
    """Update the stale workspace and start the fixed release via official VS Code web.

    Uses the existing owner-dedicated browser profile only; no cookies or tokens
    are read, copied or logged. Raises if automatic deployment cannot complete.
    """
    editor=context.new_page()
    try:
        editor.goto('https://'+q.SPACE+'.github.dev/?folder=/workspaces/mishnah-kaggle-video',
            wait_until='domcontentloaded',timeout=60000)
        end=time.monotonic()+60
        while time.monotonic()<end and not editor.url.startswith('https://'+q.SPACE+'.github.dev'):
            sleep(1)
        require(editor.url.startswith('https://'+q.SPACE+'.github.dev'),'Codespace web sign-in required in owner browser')
        editor.locator('.monaco-workbench').wait_for(timeout=60000)
        sleep(5)
        editor.keyboard.press('F1')
        sleep(1)
        editor.keyboard.type('Terminal: Create New Terminal')
        sleep(1)
        editor.keyboard.press('Enter')
        sleep(2)
        editor.locator('.xterm-screen').first.click(timeout=15000)
        editor.keyboard.type(deploy_command(),delay=1)
        editor.keyboard.press('Enter')
        sleep(2)
        if wait_ready(check_page,ref,sha,timeout=30,sleep=sleep):
            return
        # Reload the web client so the updated devcontainer.json forwardPorts applies.
        editor.reload(wait_until='domcontentloaded',timeout=60000)
        sleep(8)
        require(wait_ready(check_page,ref,sha,timeout=60,sleep=sleep),
            'Automatic workspace deployment did not become ready')
    finally:
        try:editor.close()
        except Exception:pass

def renew_command(record,ref,nonce):
    require(re.fullmatch('[a-f0-9]{40}',ref or ''),'Release ref unavailable')
    require(re.fullmatch('[0-9a-f]{16,64}',nonce or ''),'Renewal nonce invalid')
    require(re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9._-]+',q.REPO),'Repository identity')
    raw=json.dumps(record,separators=(',',':'),ensure_ascii=True).encode('utf-8')
    require(0<len(raw)<=32768,'Observation payload too large')
    b64=base64.b64encode(raw).decode('ascii')
    return ("cd /workspaces/mishnah-kaggle-video/.devcontainer && printf '%s' '"+b64+
        "' | base64 -d | timeout 25s python3 -I -B pilot_renew.py --workspace /workspaces/mishnah-kaggle-video"
        " --home \"${HOME}/.agent-cloud-pilot-v11/hermes-go-profile\" --ref "+ref+
        " --owner "+q.OWNER+" --repo "+q.REPO+" --nonce "+nonce)

def open_renew_terminal(context,sleep=time.sleep):
    editor=context.new_page()
    editor.goto('https://'+q.SPACE+'.github.dev/?folder=/workspaces/mishnah-kaggle-video',
        wait_until='domcontentloaded',timeout=60000)
    end=time.monotonic()+60
    while time.monotonic()<end and not editor.url.startswith('https://'+q.SPACE+'.github.dev'):
        sleep(1)
    require(editor.url.startswith('https://'+q.SPACE+'.github.dev'),'Codespace web sign-in required in owner browser')
    editor.locator('.monaco-workbench').wait_for(timeout=60000)
    sleep(5)
    editor.keyboard.press('F1');sleep(1)
    editor.keyboard.insertText('Terminal: Create New Terminal');sleep(1)
    editor.keyboard.press('Enter');sleep(2)
    # Best effort: expose terminal text in the DOM for bounded output parsing.
    editor.keyboard.press('F1');sleep(1)
    editor.keyboard.insertText('Toggle Screen Reader Accessibility Mode');sleep(1)
    editor.keyboard.press('Enter');sleep(1)
    editor.locator('.xterm-screen').first.click(timeout=15000)
    return editor

def terminal_text(editor):
    for selector in ('.xterm-accessibility-tree','.xterm-rows','.xterm'):
        try:
            value=editor.locator(selector).first.inner_text(timeout=2500)
            if value and value.strip():return value
        except Exception:
            pass
    return ''

def parse_renew_output(text,nonce,record_time):
    text=text or ''
    begin_token='HERMES_BEGIN '+nonce;end_token='HERMES_END '+nonce
    begins=re.findall(re.escape(begin_token)+r'\b',text)
    ends=re.findall(re.escape(end_token)+r'\b',text)
    if len(begins)>1 or len(ends)>1:raise RuntimeError('Ambiguous renewal markers')
    if len(begins)==0 or len(ends)==0:return None
    start=text.find(begin_token);stop=text.find(end_token)
    if stop<start:return None
    segment=text[start+len(begin_token):stop]
    meters_count=len(re.findall(r'METERS ',segment))
    if meters_count==0:raise RuntimeError('Missing renewal METERS output')
    if meters_count>1:raise RuntimeError('Ambiguous renewal METERS output')
    compact=''.join(segment.splitlines()).strip()
    if not compact.startswith('METERS '):raise RuntimeError('Missing renewal METERS output')
    try:data=q.strict_json(compact[len('METERS '):])
    except Exception:raise RuntimeError('Invalid renewal METERS JSON')
    require(isinstance(data,dict) and data.get('eligible') is True and data.get('blocked') is True
            and data.get('extra')=='off' and data.get('observed')==record_time,'Renewal not eligible')
    go=data.get('go')
    require(isinstance(go,dict) and bool(go) and all(isinstance(v,dict) and v.get('open') is True for v in go.values()),
        'Go window closed')
    balance=data.get('github')
    require(isinstance(balance,dict) and all(type(balance.get(k)) in (int,float) and math.isfinite(balance[k])
            and balance[k]>0 for k in ('core_hours','gb_month')),'Free allowance empty')
    return data

def renew_via_terminal(context,page,session,record,ref,*,sleep=time.sleep,timeout=35,read_output=terminal_text):
    require(type(record.get('time')) in (int,float) and math.isfinite(record['time'])
            and 0<=time.time()-record['time']<90,'Stale renewal observation')
    nonce=os.urandom(8).hex()
    command=renew_command(record,ref,nonce)
    editor=session.get('renew_editor')
    try:
        if editor is None or editor.is_closed():
            editor=open_renew_terminal(context,sleep);session['renew_editor']=editor
    except Exception:
        raise
    try:
        editor.bring_to_front()
        editor.locator('.xterm-screen').first.click(timeout=15000)
        editor.keyboard.insertText(command)
        editor.keyboard.press('Enter')
        end=time.monotonic()+timeout
        while True:
            data=parse_renew_output(read_output(editor),nonce,record['time'])
            if data is not None:return data
            if time.monotonic()>=end:raise RuntimeError('Renewal response missing')
            sleep(min(.5,max(0,end-time.monotonic())))
    finally:
        try:page.bring_to_front()
        except Exception:pass

def transmit_renewal(context,page,session,record,ref):
    if os.environ.get('HERMES_RENEW_CHANNEL')=='ssh':
        owner.transmit(record,{},None,page,session.setdefault('ssh',{}))
    else:
        renew_via_terminal(context,page,session,record,ref)

def ui_report(body,now):
    lines=[s.strip() for s in body.splitlines() if s.strip()]
    items=[]
    for i,sku in enumerate(lines):
        if 'codespaces' not in sku.lower():continue
        require(re.fullmatch('Codespaces (?:compute (?:2|4|8|16|32)-core|storage)',sku) and i+4<len(lines),'Unknown billing row')
        qty,price,gross,net=lines[i+1:i+5]
        require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)? (?:hr|GB-month)',qty) and net in ('$0','$0.00')
            and all(re.fullmatch(r'\$[0-9]+(?:\.[0-9]+)?',v) for v in (price,gross)),'Check billed amounts')
        amount,unit=qty.split()
        require(unit==('GB-month' if sku.endswith('storage') else 'hr'),'Unexpected unit')
        items.append(dict(product='Codespaces',sku=sku,grossQuantity=float(amount),netAmount=0,unitType='hours' if unit=='hr' else unit))
    require(len(items)==len({v['sku'] for v in items}) and len(items)>=2 and any(v['sku']=='Codespaces storage' for v in items),'Incomplete billing view')
    return dict(user=q.OWNER,timePeriod=dict(year=now.year,month=now.month),usageItems=items)

def report(page,now):
    try:
        data=q.github(now)
        q.remaining(data,now)
        return data
    except subprocess.CalledProcessError:
        # Some owner accounts have dashboard access without a CLI Plan grant.
        page.goto(USAGE+'?period=3&group=2')
        page.get_by_role('button',name='Group by: SKUs',exact=True).wait_for(timeout=10000)
        page.get_by_role('button',name='Timeframe: Current month',exact=True).wait_for(timeout=2000)
        table=page.get_by_role('region',name='Usage breakdown table (scrollable)',exact=True)
        table.get_by_text('Codespaces storage',exact=True).wait_for(timeout=10000)
        require(page.url.split('?')[0]==USAGE and page.locator('meta[name=user-login]').get_attribute('content')==q.OWNER,'Usage account')
        month=calendar.month_abbr[now.month]
        require(page.get_by_text(re.compile('^Usage for '+month+' 1 - '+month+' [0-9]+, '+str(now.year))).count()==1,'Billing month')
        return ui_report(table.inner_text(),now)

def refresh(budget,go,usage):
    start_time=time.time()
    for page in (budget,go):
        res=page.reload(timeout=18000)
        require(res and res.status==200,'Owner dashboard unavailable')
    go.get_by_role('switch').first.wait_for(timeout=12000)
    budget.get_by_role('row').filter(has_text='Codespaces').first.wait_for(timeout=12000)
    observation=owner.metered_screens(budget,go)
    now=q.utc()
    observation['report']=report(usage,now)
    observation['time']=start_time
    require(0<=time.time()-start_time<80 and min(q.remaining(observation['report'],now).values())>0,'Stale or empty allowance')
    return observation

def wait_private():
    for seconds in (1,2,3,4,6,8,10,12,15,20,25,30):
        if q.private_port(cli('codespace','ports','-c',q.SPACE,'--json','sourcePort,visibility')):return
        time.sleep(seconds)
    raise RuntimeError('Forwarding not ready')

def join(page):
    # Top-level auth can take several redirects. Do not probe /ready cross-site.
    # A cold start may take longer than a warm reconnect to register forwarding
    # and bind the server; keep retrying 404/502/503/504 for up to ~75 seconds.
    for i in range(12):
        res=page.goto(owner.BASE+'/entry',timeout=45000)
        if res and res.status==200 and res.headers.get('x-hermes-page')=='1':
            page.wait_for_url(owner.BASE+'/home',timeout=15000)
            page.wait_for_function("typeof csrf==='string' && !!csrf",timeout=16000)
            return
        if page.url.startswith('https://github.com/') or page.url.startswith('https://'+q.SPACE+'.github.dev/'):
            page.bring_to_front()
            page.wait_for_url(owner.BASE+'/home',timeout=150000)
            page.wait_for_function("typeof csrf==='string' && !!csrf",timeout=16000)
            return
        require(res and res.status in (404,502,503,504) and page.url==owner.BASE+'/entry','Private access failed')
        page.wait_for_timeout(min((i+1)*1200,6000))
    raise RuntimeError('Private server not ready')

def renew_due(age,busy,requested):
    return age>=95 and (busy or requested)

def serve(page,dashboards,context=None,ref=None):
    session={}
    last=None
    # The launcher only observes two demand bits. It never receives the prompt.
    while not page.is_closed():
        if page.url==owner.BASE+'/home':
            busy,requested=page.evaluate("""()=>{
                if (!window.hermesBeforeSend) window.hermesBeforeSend=()=>new Promise(resolve=>{
                    const finish=()=>{delete window.hermesRequested;resolve()}
                    window.hermesRequested=finish
                    setTimeout(()=>{if(window.hermesRequested===finish)finish()},90000)
                })
                return [!!document.querySelector('article[data-state="running"],article[data-state="queued"]'),
                    !!window.hermesRequested]}""")
            if last is None or renew_due(time.time()-last,busy,requested):
                try:
                    record=refresh(*dashboards)
                    transmit_renewal(context,page,session,record,ref)
                    last=record['time']
                    page.bring_to_front()
                except Exception:
                    if not page.is_closed() and page.url==owner.BASE+'/home':
                        page.evaluate("()=>{delete window.hermesBeforeSend;window.hermesRequested?.()}")
                    raise
            if requested and page.url==owner.BASE+'/home':page.evaluate("()=>window.hermesRequested?.()")
        page.wait_for_timeout(500)

def remembered_go():
    pin=Path.home()/'.hermes-owner-browser'/'go-workspace.txt'
    if pin.is_file() and not pin.is_symlink():
        value=pin.read_text().strip()
        if re.fullmatch(r'https://opencode\.ai/console/(?:workspace/)?(?:wrk|org)_[a-zA-Z0-9_-]{1,60}/go/?',value):
            return value
    return owner.CONSOLE

def login_mode():
    """One-click official owner sign-in into the dedicated browser profile only."""
    from playwright.sync_api import sync_playwright
    profile=Path.home()/'.hermes-owner-browser'
    profile.mkdir(mode=0o700,exist_ok=True)
    opts={'channel':'msedge'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
    with sync_playwright() as pw:
        context=pw.chromium.launch_persistent_context(str(profile),headless=False,locale='en-US',**opts)
        try:
            b,g=context.new_page(),context.new_page()
            b.goto(owner.BUDGETS)
            g.goto(remembered_go())
            print('Hermes sign-in: use the official GitHub and OpenCode pages in this window.',flush=True)
            end=time.monotonic()+300
            while True:
                try:
                    owner.screens(b,g)
                    break
                except Exception:
                    require(time.monotonic()<end,'Sign in to GitHub and the OpenCode Go workspace in the opened window')
                    b.wait_for_timeout(1500)
            pin=profile/'go-workspace.txt'
            if not pin.is_symlink():pin.write_text(g.url)
            print('Official owner sign-in verified. This window will close.',flush=True)
            b.wait_for_timeout(2000)
        finally:context.close()

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--login',action='store_true')
    args=parser.parse_args()
    if args.login:
        login_mode();return
    from playwright.sync_api import sync_playwright
    require(q.gh_json('user')['login']==q.OWNER,'Wrong GitHub CLI account')
    profile=Path.home()/'.hermes-owner-browser'
    profile.mkdir(mode=0o700,exist_ok=True)
    opts={'channel':'msedge'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
    with sync_playwright() as pw:
        context=pw.chromium.launch_persistent_context(str(profile),headless=False,locale='en-US',**opts)
        try:
            b,g,u=[context.new_page() for _ in range(3)]
            b.goto(owner.BUDGETS)
            g.goto(remembered_go())
            end=time.monotonic()+300
            print('Hermes | GitHub + OpenCode Go',flush=True)
            while True:
                try:owner.screens(b,g);break
                except Exception:
                    require(time.monotonic()<end,'Select the subscribed Go workspace and verify both dashboards')
                    b.wait_for_timeout(1500)
            pin=profile/'go-workspace.txt'
            if not pin.is_symlink():pin.write_text(g.url)
            # Fail closed before any start or chat entry unless official auth,
            # payer, the $0 usage block and remaining free allowance all hold.
            verify_owner(b,g,u)
            def check():
                rec=refresh(b,g,u)
                return q.remaining(rec['report'],q.utc())
            wake(lambda:q.gh_json(ENDPOINT),check,start)
            ref,sha=branch_release()
            page=context.new_page()
            if not wait_ready(page,ref,sha,timeout=15):
                deploy_in_web_terminal(context,page,ref,sha)
            wait_private()
            join(page)
            validate_entry(page,ref,sha)
            page.bring_to_front()
            try:serve(page,(b,g,u),context,ref)
            except Exception:
                print('Owner renewal unavailable. The current chat remains open. No automatic retry.',flush=True)
                while not page.is_closed():page.wait_for_timeout(2000)
        finally:context.close()

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('Stopped:',str(exc) if type(exc)==RuntimeError else type(exc).__name__)
        sys.exit(1)
