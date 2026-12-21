"""Run on the owner's Windows/Linux desktop, never inside a chat worker."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, webbrowser
from pathlib import Path
from urllib.parse import urlsplit
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot_quota as q
from pilot_switch import FILES,require,digest

ROOT=Path(__file__).resolve().parent
BASE='https://'+q.SPACE+'-8765.app.github.dev'
BUDGETS='https://github.com/settings/billing/budgets'
CONSOLE='https://opencode.ai/console'
def require_payer(info):
    require((info.get('billable_owner') or {}).get('login')==q.OWNER,'Unknown payer')

def available():
    info=q.gh_json('user/codespaces/'+q.SPACE)
    require(info.get('state')=='Available','Codespace is not already running. No SSH attempted.')
    require_payer(info)
    require(info['name']==q.SPACE and info['owner']['login']==q.OWNER and
            info['repository']['full_name']==q.REPO,'Codespace identity')

def budget_line(rows):
    rows=[' '.join(line.split()) for line in rows if re.search(r'\bCodespaces\b',line)]
    if len(rows)!=1:return
    line=rows[0]
    if q.budget_blocked(line):return line
    if re.fullmatch(r'Account '+re.escape(q.OWNER)+r' · Codespaces \$0\.00 / \$0\.00 spent 100% Usage blocked',line):
        return 'Codespaces $0.00 Usage blocked'
    if re.fullmatch(r'Codespaces (?:Product )?(?:Budget )?\$0(?:\.00)? (?:Stop usage )?Usage blocked',line):
        return 'Codespaces $0.00 Usage blocked'

def screens(gh,go):
    require(gh.url.rstrip('/')==BUDGETS,'GitHub personal budget page')
    m=re.fullmatch(r'https://opencode\.ai/console/(?:workspace/)?((?:wrk|org)_[a-zA-Z0-9_-]{1,60})/go/?',go.url)
    require(m,'Open the Go page of the subscribed workspace')
    require(gh.locator('meta[name=user-login]').get_attribute('content',timeout=1500)==q.OWNER,'account mismatch')
    line=budget_line(gh.get_by_role('row').all_inner_texts())
    require(line,'Cannot verify a single Codespaces zero budget with Usage blocked')
    verified=[]
    for label in ('Use balance','Extra usage'):
        item=go.get_by_role('switch',name=label,exact=True)
        count=item.count()
        if not count:continue
        require(count==1 and item.is_visible(),'Ambiguous Go fallback switch')
        require(item.get_attribute('aria-checked')=='false','Paid fallback is on or unknown')
        verified.append(label)
    require(verified,'No identifiable Go fallback switch')
    return dict(time=time.time(),user=q.OWNER,budget=line,workspace=m[1],control=verified[0],state='false')

def metered_screens(gh,go):
    record=screens(gh,go)
    text=go.get_by_role('region',name='Go usage limits',exact=True).inner_text(timeout=4000)
    labels=('5-hour window','Weekly','Monthly')
    values=[]
    for label in labels:
        pattern=r'\b'+re.escape(label)+r'\b'
        matches=re.findall(pattern+r'\s+([0-9]{1,3})% used\b',text)
        require(len(re.findall(pattern,text))==len(matches)==1,'Go window missing or ambiguous')
        values.append(int(matches[0]))
    require(text.count('%')==len(labels) and max(values)<100,'Go window closed or unknown')
    return record

def validate_entry(page,ref=None,sha=None):
    res=page.goto(BASE+'/entry',timeout=25000)
    require(res and res.status==200 and res.headers.get('x-hermes-page')=='1','entry login required')
    page.wait_for_url(BASE+'/home',timeout=8000)
    page.wait_for_function("typeof csrf==='string' && !!csrf",timeout=10000)
    if ref:
        result=page.evaluate("""async()=>{let r=await fetch('/ready',{redirect:'error',cache:'no-store'})
            return [r.status,r.headers.get('X-Hermes-Release'),r.headers.get('X-Hermes-SHA256'),await r.text()]}""")
        require(result==[200,ref,sha,'true'],'wrong external process')

def packet_for(ref):
    if not ref:return {}
    require(re.fullmatch('[a-f0-9]{40}',ref),'full approved commit required')
    root=ROOT/'releases'/ref
    files={n:(root/n).read_bytes().decode() for n in (*FILES,'SHA256SUMS')}
    expected=''.join(digest(root/n)+'  '+n+'\n' for n in FILES)
    require(files['SHA256SUMS']==expected and digest(root/'SHA256SUMS')==(ROOT/'candidate.sha256').read_text().strip(),'modified package')
    return dict(pin=digest(root/'SHA256SUMS'),files=files)

def transmit(record,packet,ref,page,session=None):
    # Fresh random destination per session. Only the two owner helpers are copied.
    available()
    folder='.hermes-owner-'+os.urandom(12).hex()
    ssh=['gh','codespace','ssh','-c',q.SPACE,'--','-T']
    env={k:v for k,v in os.environ.items() if k not in ('GH_DEBUG','OPENCODE_GO_API_KEY')}
    def run(args):
        subprocess.run(args,check=True,timeout=45,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if session and not ref:
        folder=session['folder']
        require(re.fullmatch(r'\.hermes-owner-[0-9a-f]{24}',folder),'session path')
    else:
        run(ssh+['mkdir -m 700 '+folder])
        run(['gh','codespace','cp','-c',q.SPACE,str(ROOT/'pilot_switch.py'),str(ROOT/'pilot_quota.py'),'remote:'+folder+'/'])
        if session is not None and not ref:session['folder']=folder
    command='python3 -I -B '+folder+'/pilot_switch.py'
    if ref:command+=' --activate '+ref
    with subprocess.Popen(ssh+[command],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,text=True,encoding='utf-8') as proc:
        require(0<=time.time()-record['time']<90,'Stale owner check')
        proc.stdin.write(json.dumps(dict(packet,observation=record))+'\n')
        proc.stdin.flush()
        success=False
        for raw in proc.stdout:
            key,_,msg=raw.strip().partition(' ')
            if key=='METERS':
                data=json.loads(msg)
                print('Eligible:',data.get('eligible') is True,'Go:',data.get('go'),'GitHub:',data.get('github'),flush=True)
                success=not ref and data.get('eligible') is True
            elif key=='CANDIDATE' and ref:
                try:
                    sha=hashlib.sha256(packet['files']['pilot_chat.py'].encode()).hexdigest()
                    require(msg==sha,'process mismatch')
                    validate_entry(page,ref,sha)
                    reply='entry '+ref
                except Exception:reply='reject'
                proc.stdin.write(reply+'\n');proc.stdin.flush()
            elif key=='ACTIVE':success=bool(ref and msg==ref)
            elif key in ('RESTORED','STOP'):print(key,msg[:90])
        require(proc.wait(timeout=20)==0 and success,'Owner checks incomplete. Do not retry an uncertain switch without inspecting /ready.')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--activate',metavar='APPROVED_SHA')
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    if args.open:
        webbrowser.open(BASE+'/entry')
        return
    packet=packet_for(args.activate)
    require(q.gh_json('user')['login']==q.OWNER,'Wrong GitHub CLI account')
    available()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        # Dedicated local browser profile. No reading cookies, passwords, headers or storage.
        profile=Path.home()/'.hermes-owner-browser'
        profile.mkdir(mode=0o700,exist_ok=True)
        kwargs={'channel':'msedge'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')}
        browser=pw.chromium.launch_persistent_context(str(profile),headless=False,locale='en-US',**kwargs)
        try:
            budget=browser.new_page()
            budget.goto(BUDGETS)
            go=browser.new_page()
            go.goto(CONSOLE)
            print('Sign in to GitHub budgets and the OpenCode Go workspace in this browser. No settings will be changed.')
            deadline=time.monotonic()+300
            while True:
                try:screens(budget,go);break
                except Exception:
                    require(time.monotonic()<deadline,'Budget page or Go switch unavailable, ambiguous or paid')
                    time.sleep(2)
            page=browser.new_page()
            validate_entry(page)
            budget.reload();go.reload()
            go.get_by_role('switch').first.wait_for(timeout=15000)
            budget.get_by_role('row').filter(has_text='Codespaces').first.wait_for(timeout=15000)
            record=metered_screens(budget,go)
            current=q.utc()
            report=q.github(current)
            balance=q.remaining(report,current)
            require(min(balance.values())>0,'No included compute or storage left')
            record['report']=report
            transmit(record,packet,args.activate,page)
            print('Owner checks passed.',flush=True)
        finally:browser.close()

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('Stopped:',str(exc) if type(exc)==RuntimeError else type(exc).__name__)
        sys.exit(1)
