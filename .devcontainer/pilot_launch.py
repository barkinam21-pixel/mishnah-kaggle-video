"""Owner desktop launcher. No listener, background service, token store or deployment."""
import os, sys, time, re, shutil, math, subprocess, json, calendar
from pathlib import Path
from urllib.parse import urlsplit
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_owner as owner
import pilot_quota as q
from pilot_switch import require

ENDPOINT='user/codespaces/'+q.SPACE
USAGE='https://github.com/settings/billing/usage'
def identity(data):
    require(data.get('name')==q.SPACE and data.get('owner',{}).get('login')==q.OWNER
        and data.get('repository',{}).get('full_name')==q.REPO,'Wrong Codespace')
    return data.get('state')

def wake(api,check,post,sleep=time.sleep):
    data=api()
    state=identity(data)
    if state=='Available':return
    if state=='Shutdown':
        require((data.get('billable_owner') or {}).get('login')==q.OWNER,'Unknown payer')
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
    # Dashboard reads alone cannot prove private forwarding and a current rollback.
    raise RuntimeError('Cannot verify private port and recovery while stopped. No start sent.')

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
    observation=owner.screens(budget,go)
    text=go.get_by_role('region',name='Go usage limits',exact=True).inner_text(timeout=4000)
    values=re.findall(r'(?:5-hour window|Weekly|Monthly)\s+([0-9]{1,3})% used',text)
    require(len(values)==3 and all(int(v)<100 for v in values),'Go window closed or unknown')
    now=q.utc()
    observation['report']=report(usage,now)
    observation['time']=start_time
    require(0<=time.time()-start_time<80 and min(q.remaining(observation['report'],now).values())>0,'Stale or empty allowance')
    return observation

def wait_private():
    for seconds in (1,2,3,4,6,8,10,12):
        rows=json.loads(cli('codespace','ports','-c',q.SPACE,'--json','sourcePort,visibility'))
        hits=[r['visibility'] for r in rows if r['sourcePort']==8765]
        if hits:
            require(hits==['private'],'Port is not private')
            return
        time.sleep(seconds)
    raise RuntimeError('Forwarding not ready')

def join(page):
    # Top-level auth can take several redirects. Do not probe /ready cross-site.
    for i in range(6):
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
        page.wait_for_timeout((i+1)*1200)
    raise RuntimeError('Private server not ready')

def renew_due(age,busy,requested):
    return age>=95 and (busy or requested)

def serve(page,dashboards):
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
                    owner.transmit(record,{},None,page,session)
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

def main():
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
            def check():
                rec=refresh(b,g,u)
                return q.remaining(rec['report'],q.utc())
            wake(lambda:q.gh_json(ENDPOINT),check,start)
            wait_private()
            page=context.new_page()
            join(page)
            page.bring_to_front()
            try:serve(page,(b,g,u))
            except Exception:
                print('Owner renewal unavailable. The current chat remains open. No automatic retry.',flush=True)
                while not page.is_closed():page.wait_for_timeout(2000)
        finally:context.close()

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('Stopped:',str(exc) if type(exc)==RuntimeError else type(exc).__name__)
        sys.exit(1)
