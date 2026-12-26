"""Owner desktop launcher. No listener, background service, token store or deployment."""
import os, sys, time, re, shutil, math, subprocess, json, calendar, base64, hashlib, html
from pathlib import Path
from urllib.parse import urlsplit, urljoin
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_owner as owner
import pilot_quota as q
from pilot_switch import require

ENDPOINT='user/codespaces/'+q.SPACE
USAGE='https://github.com/settings/billing/usage'
BRANCH='hermes-lab-ad71824'
BROWSER_PROFILES={'chrome':'.hermes-owner-chrome','edge':'.hermes-owner-browser'}
BROWSER_CHANNELS={'chrome':'chrome','edge':'msedge'}
GO_CONSOLE='https://opencode.ai/console'
GO_FALLBACK='https://opencode.ai/console/go'
GO_PATH=re.compile(r'^/console/(?:workspace/)?((?:wrk|org)_[A-Za-z0-9_-]{1,60})/go/?$')
WS_PATH=re.compile(r'^/console/(?:workspace/)?((?:wrk|org)_[A-Za-z0-9_-]{1,60})(?:/.*)?$')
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

def require_running_state(state):
    require(state=='Available','Codespace is stopped or not ready. Start it manually, then reopen Hermes. No automatic start was sent.')
    return state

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
        require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)? (?:hr|hours|GB-month|gigabyte-months)',qty) and net in ('$0','$0.00')
            and all(re.fullmatch(r'\$[0-9]+(?:\.[0-9]+)?',v) for v in (price,gross)),'Check billed amounts')
        amount,unit=qty.split()
        require(unit in (('GB-month','gigabyte-months') if sku.endswith('storage') else ('hr','hours')),'Unexpected unit')
        items.append(dict(product='Codespaces',sku=sku,grossQuantity=float(amount),netAmount=0,
                          unitType='GB-month' if sku.endswith('storage') else 'hours'))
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

def resolve_browser(browser=None):
    if browser is None:
        browser=(os.environ.get('HERMES_OWNER_BROWSER') or '').strip().lower() or None
    if browser is None:
        home=Path.home()
        browser='chrome' if (home/BROWSER_PROFILES['chrome']).is_dir() else 'edge'
    require(browser in BROWSER_PROFILES,'Unsupported browser: use chrome or edge')
    return browser

def launch_options(browser=None,profile=None):
    browser=resolve_browser(browser)
    p=Path(profile).expanduser() if profile else Path.home()/BROWSER_PROFILES[browser]
    require(p.name.startswith('.hermes-owner'),'Dedicated .hermes-owner profile required')
    opts={'channel':BROWSER_CHANNELS[browser]} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
    return browser,p,opts

def remembered_go(profile=None):
    base=Path(profile) if profile is not None else Path.home()/BROWSER_PROFILES[resolve_browser()]
    pin=base/'go-workspace.txt'
    if pin.is_file() and not pin.is_symlink():
        value=pin.read_text().strip()
        if go_workspace_valid(value):
            return value
    return GO_CONSOLE

def go_workspace_id(url):
    if not isinstance(url,str):return None
    try:u=urlsplit(url)
    except Exception:return None
    if (u.scheme!='https' or u.netloc!='opencode.ai' or u.username or u.password or u.port
            or u.query or u.fragment):return None
    m=GO_PATH.fullmatch(u.path)
    return m.group(1) if m else None

def go_workspace_valid(url):
    return go_workspace_id(url) is not None

def workspace_candidates(hrefs,current_url=None):
    base=(current_url if isinstance(current_url,str) and current_url.startswith('https://opencode.ai/')
          else GO_CONSOLE)
    found={}
    for raw in list(hrefs or [])+([current_url] if current_url else []):
        if not isinstance(raw,str):continue
        href=raw.strip()
        if not href or href.startswith(('javascript:','data:','mailto:')):continue
        try:u=urlsplit(urljoin(base,href))
        except Exception:continue
        if (u.scheme!='https' or u.netloc!='opencode.ai' or u.username or u.password or u.port):
            continue
        m=GO_PATH.fullmatch(u.path)
        if m:
            wid=m.group(1);found[wid]='https://opencode.ai/console/'+wid+'/go';continue
        m=WS_PATH.fullmatch(u.path)
        if m:found.setdefault(m.group(1),'https://opencode.ai/console/'+m.group(1)+'/go')
    return [found[wid] for wid in sorted(found)]

def page_hrefs(page):
    try:
        return page.locator('a[href]').evaluate_all(
            "els => els.map(e => e.getAttribute('href')).filter(Boolean)")
    except Exception:
        try:
            return page.evaluate(
                "() => Array.from(document.querySelectorAll('a[href]')).map(a => a.getAttribute('href')).filter(Boolean)")
        except Exception:
            return []

def chooser_html(urls):
    valid=[]
    for url in urls:
        wid=go_workspace_id(url)
        if wid:valid.append((url,wid))
    items=([(url,'סביבת Go — '+wid) for url,wid in valid] if valid
           else [(GO_FALLBACK,'פתח את OpenCode Go')])
    links=''.join('<li><a href="'+html.escape(url,quote=True)+'">'+html.escape(label)+'</a></li>'
                  for url,label in items)
    return ('<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Hermes — בחירת סביבת Go</title>'
            '<style>body{background:#0b1220;color:#eef7ff;font:20px system-ui;display:grid;place-items:center;min-height:100vh;margin:0}'
            'main{width:min(92%,460px);text-align:center}a{display:block;padding:18px;margin:14px 0;border-radius:16px;'
            'background:#84ebcc;color:#082820;text-decoration:none;font-weight:700}li{list-style:none}</style>'
            '<main><h1>Hermes</h1><p>בחרו בלחיצה אחת את סביבת Go המנויה</p><ul>'+links+'</ul></main></html>')

def show_workspace_chooser(page,urls):
    try:page.set_content(chooser_html(urls))
    except Exception:pass

def advance_login_route(page,state,sleep=time.sleep):
    url=str(getattr(page,'url',''))
    if go_workspace_valid(url):return 'ready'
    try:parsed=urlsplit(url)
    except Exception:return 'not-opencode'
    if parsed.scheme!='https' or parsed.netloc!='opencode.ai':return 'not-opencode'
    path=parsed.path
    if '/login' in path or '/signin' in path or '/sign-in' in path:return 'sign-in'
    cands=workspace_candidates(page_hrefs(page),url)
    if len(cands)==1:
        target=cands[0]
        if target not in state.setdefault('navigated',set()):
            state['navigated'].add(target)
            try:page.goto(target,wait_until='domcontentloaded',timeout=30000)
            except Exception:return 'error'
            sleep(1)
        return 'navigated' if go_workspace_valid(getattr(page,'url','')) else 'pending'
    if len(cands)>1:
        sig=tuple(cands)
        if state.get('chooser')!=sig:
            show_workspace_chooser(page,cands);state['chooser']=sig
        return 'choose'
    state['none_count']=state.get('none_count',0)+1
    if not state.get('official_tried') and path in ('/console','/console/','/console/go','/console/go/'):
        state['official_tried']=True
        try:page.goto(GO_FALLBACK,wait_until='domcontentloaded',timeout=30000)
        except Exception:return 'error'
        sleep(1)
        return 'official-go'
    if state['none_count']>=6 and state.get('chooser')!='fallback':
        show_workspace_chooser(page,[]);state['chooser']='fallback'
        return 'choose'
    return 'none'

def go_control_status(go):
    try:
        verified=[]
        for label in ('Use balance','Extra usage'):
            item=go.get_by_role('switch',name=label,exact=True)
            count=item.count()
            if not count:continue
            if count!=1 or not item.is_visible():return 'ambiguous'
            if item.get_attribute('aria-checked')!='false':return 'on'
            verified.append(label)
        return 'verified' if verified else 'missing'
    except Exception:return 'unknown'

def login_diagnostics(budget,go):
    """Safe fixed-code diagnostics only; never includes URLs, account data or secrets."""
    diag=dict(github_budget_page='unknown',owner_identity='unknown',
              go_workspace_route='unknown',go_controls='unknown')
    try:
        burl=str(budget.url);parts=urlsplit(burl)
        if burl.rstrip('/')==owner.BUDGETS.rstrip('/'):diag['github_budget_page']='recognized'
        elif parts.netloc in ('github.com','www.github.com') and any(x in parts.path for x in ('/login','/sessions','/signup')):
            diag['github_budget_page']='sign-in'
        else:diag['github_budget_page']='not-recognized'
    except Exception:diag['github_budget_page']='unavailable'
    try:
        meta=budget.locator('meta[name=user-login]')
        value=meta.get_attribute('content',timeout=1500) if meta.count() else None
        if value==q.OWNER:diag['owner_identity']='matched'
        elif value:diag['owner_identity']='different-account'
        else:diag['owner_identity']='not-recognized'
    except Exception:diag['owner_identity']='not-recognized'
    try:
        gurl=str(go.url)
        if go_workspace_valid(gurl):diag['go_workspace_route']='matched'
        else:
            parts=urlsplit(gurl)
            if parts.scheme=='https' and parts.netloc=='opencode.ai':
                if any(x in parts.path for x in ('/login','/signin','/sign-in')):diag['go_workspace_route']='sign-in'
                elif parts.path.startswith('/console'):diag['go_workspace_route']='console-not-workspace'
                else:diag['go_workspace_route']='not-recognized'
            else:diag['go_workspace_route']='not-recognized'
    except Exception:diag['go_workspace_route']='unavailable'
    diag['go_controls']=go_control_status(go)
    return diag

def diagnostics_line(diag):
    return 'sign-in status: '+' '.join(k+'='+diag[k] for k in
        ('github_budget_page','owner_identity','go_workspace_route','go_controls'))

def login_mode(browser=None,profile=None,timeout=1200,sleep=time.sleep):
    """One-click official owner sign-in into the dedicated browser profile only."""
    require(type(timeout) in (int,float) and 30<=timeout<=3600,'Invalid login timeout')
    browser,profile,opts=launch_options(browser,profile)
    from playwright.sync_api import sync_playwright
    profile.mkdir(mode=0o700,exist_ok=True)
    with sync_playwright() as pw:
        context=pw.chromium.launch_persistent_context(str(profile),headless=False,locale='en-US',**opts)
        try:
            b,g=context.new_page(),context.new_page()
            b.goto(owner.BUDGETS)
            g.goto(remembered_go(profile))
            print('Hermes sign-in: use the official GitHub and OpenCode pages in this window.',flush=True)
            end=time.monotonic()+timeout
            route_state={};last_diag=None
            while True:
                try:advance_login_route(g,route_state,sleep=sleep)
                except Exception:pass
                try:
                    owner.screens(b,g)
                    break
                except Exception:
                    require(time.monotonic()<end,'Sign in to GitHub and the OpenCode Go workspace in the opened window')
                    line=diagnostics_line(login_diagnostics(b,g))
                    if line!=last_diag:
                        print(line,flush=True);last_diag=line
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
    parser.add_argument('--browser',choices=('chrome','edge'),default=None)
    parser.add_argument('--profile',default=None)
    parser.add_argument('--login-timeout',type=int,default=1200)
    args=parser.parse_args()
    if args.login:
        login_mode(args.browser,args.profile,args.login_timeout);return
    from playwright.sync_api import sync_playwright
    require(q.gh_json('user')['login']==q.OWNER,'Wrong GitHub CLI account')
    browser,profile,opts=launch_options(args.browser,args.profile)
    profile.mkdir(mode=0o700,exist_ok=True)
    with sync_playwright() as pw:
        context=pw.chromium.launch_persistent_context(str(profile),headless=False,locale='en-US',**opts)
        try:
            b,g,u=[context.new_page() for _ in range(3)]
            b.goto(owner.BUDGETS)
            g.goto(remembered_go(profile))
            require(type(args.login_timeout) in (int,float) and 30<=args.login_timeout<=3600,'Invalid login timeout')
            end=time.monotonic()+args.login_timeout
            print('Hermes | GitHub + OpenCode Go ('+browser+')',flush=True)
            route_state={};last_diag=None
            while True:
                try:advance_login_route(g,route_state)
                except Exception:pass
                try:owner.screens(b,g);break
                except Exception:
                    require(time.monotonic()<end,'Select the subscribed Go workspace and verify both dashboards')
                    line=diagnostics_line(login_diagnostics(b,g))
                    if line!=last_diag:
                        print(line,flush=True);last_diag=line
                    b.wait_for_timeout(1500)
            pin=profile/'go-workspace.txt'
            if not pin.is_symlink():pin.write_text(g.url)
            # Fail closed before chat entry unless official auth, payer, the $0
            # usage block and remaining free allowance all hold. Never start a
            # stopped Codespace automatically: Bar or Dot wakes it manually.
            state,record,balance=verify_owner(b,g,u)
            require_running_state(state)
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
