"""Read-only account probes. The interactive owner bridge is outside the model's toolset."""
import concurrent.futures
import datetime as dt
import http.client
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

OWNER='barkinam21-pixel'
SPACE='fluffy-disco-xr9x5v466q99h9qw'
REPO=OWNER+'/mishnah-kaggle-video'
WINDOWS=('rolling','weekly','monthly')
HOME=Path.home()/'.agent-cloud-pilot-v11'/'hermes-go-profile'
OBS='owner-meters.json'
MAX_AGE=180

def utc():
    return dt.datetime.now(dt.timezone.utc)

def strict_json(raw):
    # Account evidence must not silently choose the last of conflicting keys.
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('duplicate JSON key')
            result[key]=value
        return result
    def invalid_constant(_):
        raise ValueError('non-finite JSON constant')
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_constant)

def private_port(raw):
    """Return False only for a well-formed list that has not registered 8765 yet."""
    rows=strict_json(raw)
    if not isinstance(rows,list):raise ValueError('port list')
    seen=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError('port row')
        port=row.get('sourcePort')
        if (type(port)!=int or not 1<=port<=65535 or port in seen
                or row.get('visibility') not in ('private','org','public')):
            raise ValueError('ambiguous port evidence')
        if port==8765 and row['visibility']!='private':raise ValueError('port visibility')
        seen.add(port)
    return 8765 in seen

def get_go(path='/inference/go/v1/usage'):
    key=os.environ['OPENCODE_GO_API_KEY']
    if not key or not key.isascii() or any(c.isspace() for c in key):raise ValueError()
    conn=http.client.HTTPSConnection('opencode.ai',timeout=6)
    try:
        conn.request('GET',path,headers={'Authorization':'Bearer '+key,'Accept':'application/json'})
        response=conn.getresponse()
        if response.status!=200:raise ValueError()
        data=response.read(65537)
        if len(data)>65536:raise ValueError()
        return strict_json(data)
    finally:conn.close()

def workspace():
    wid=get_go('/console/api/v2/me')['workspace']['id']
    if not re.fullmatch(r'(wrk|org)_[A-Za-z0-9_-]{1,60}',wid):raise ValueError()
    return wid

def windows(data,now):
    result={}
    for name in WINDOWS:
        m=data['usage'][name]
        percent=m.get('percent')
        if type(percent)!=int or not 0<=percent<=100 or m.get('status') not in ('ok','rate-limited'):
            raise ValueError()
        reset=dt.datetime.fromisoformat(m['resetsAt'].replace('Z','+00:00'))
        if reset.tzinfo is None or reset<=now:raise ValueError()
        result[name]=dict(used=percent,reset=reset.isoformat(),open=m['status']=='ok' and percent<100)
    return result

def gh_json(path):
    env={k:os.environ[k] for k in ('HOME','PATH','GH_TOKEN','GITHUB_TOKEN','GH_CONFIG_DIR','USERPROFILE','APPDATA','SystemRoot') if k in os.environ}
    env.update(GH_HOST='github.com',GH_PROMPT_DISABLED='1')
    raw=subprocess.check_output(['gh','api',path],env=env,timeout=10,stderr=subprocess.DEVNULL)
    return strict_json(raw)

def github(now):
    return gh_json(f'users/{OWNER}/settings/billing/usage/summary?year={now.year}&month={now.month}&product=Codespaces')

def remaining(data,now):
    period=data['timePeriod']
    if data['user']!=OWNER or (period['year'],period['month'])!=(now.year,now.month):
        raise ValueError()
    items=data['usageItems']
    if not isinstance(items,list) or not items:raise ValueError()
    hours=storage=0
    seen=set()
    for item in items:
        qty=item['grossQuantity']
        if (item['product'].lower()!='codespaces' or type(qty) not in (int,float)
                or not math.isfinite(qty) or qty<0 or type(item['netAmount']) not in (int,float) or item['netAmount']!=0):
            raise ValueError()
        unit=item['unitType'].lower().replace(' ','-')
        sku=re.sub('[ _-]+',' ',item['sku'].lower())
        match=re.fullmatch(r'codespaces (?:compute )?(2|4|8|16|32) cores?(?: compute)?',sku)
        if match and unit in ('hours','hour'):
            hours+=int(match[1])*qty
            seen.add('compute')
        elif sku=='codespaces storage' and unit in ('gb-month','gb-months','gbmonth'):
            storage+=qty
            seen.add('storage')
        else:raise ValueError()
    # Missing rows are unknown, even if one category really had zero usage.
    if seen!={'compute','storage'}:raise ValueError('Incomplete Codespaces report')
    # Conservative Free allowance. Billing reports can lag consumption.
    return dict(core_hours=math.floor((120-hours)*100)/100,gb_month=math.floor((15-storage)*100)/100)

def install_observation(home,record):
    # Called only by the owner's SSH command. No HTTP route accepts an observation.
    with tempfile.NamedTemporaryFile(mode='w',dir=home,delete=False) as f:
        json.dump(record,f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,home/OBS)

def observation(home,now):
    path=home/OBS
    st=path.lstat()
    if path.is_symlink() or st.st_uid!=os.getuid() or st.st_mode&0o077 or not path.is_file() or st.st_size>65536:
        raise ValueError()
    record=strict_json(path.read_bytes())
    age=now.timestamp()-record['time']
    if not 0<=age<MAX_AGE or record['user']!=OWNER:raise ValueError()
    return record

def budget_blocked(row):
    return bool(re.fullmatch(r'Codespaces \$0(?:\.00)? Usage blocked',row))

def attempt(fn,*args):
    try:return fn(*args)
    except Exception:return None  # Never propagate account response, CLI diagnostics or identifiers.

def collect(home=HOME,now=None):
    now=now or utc()
    record=attempt(observation,home,now) or {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        go=pool.submit(attempt,get_go)
        account=pool.submit(attempt,workspace) if record else None
        report=pool.submit(attempt,github,now) if not record else None
        meters=attempt(windows,go.result(),now)
        balance=attempt(remaining,record.get('report') if record else report.result(),now)
        wid=account.result() if account else None
    state=None
    if wid and record.get('workspace')==wid and record.get('control') in ('Use balance','Extra usage'):
        state={'false':'off','true':'on'}.get(record.get('state'))
    blocked=budget_blocked(record.get('budget','')) if record else None
    eligible=bool(meters and all(m['open'] for m in meters.values()) and state=='off'
                  and blocked and balance and balance['core_hours']>0 and balance['gb_month']>0)
    return dict(checked=now.isoformat(),observed=record.get('time'),go=meters,github=balance,
                extra=state,blocked=blocked,eligible=eligible)

_lock=threading.Lock()
_last=None
def status():
    global _last
    with _lock:
        try:stamp=(HOME/OBS).stat().st_mtime_ns
        except OSError:stamp=None
        if not _last or time.monotonic()-_last[0]>25 or stamp!=_last[2]:
            _last=(time.monotonic(),collect(),stamp)
        return _last[1]

def worker_window():
    """Authorize and cap a job using one immutable observation, even across refreshes."""
    data=status()
    now=utc().timestamp()
    if not data['eligible'] or not 0<=now-data['observed']<MAX_AGE:return None
    hard_end=meter_end(data)
    expiry=min(data['observed']+MAX_AGE,hard_end)
    return (expiry,hard_end) if expiry>now else None

def deadline():
    window=worker_window()
    return window[0] if window else None

def permitted():
    return deadline() is not None

if __name__=='__main__':
    print(json.dumps(collect(),indent=2))

def meter_end(data):
    return min(dt.datetime.fromisoformat(m['reset']).timestamp() for m in data['go'].values())

def renew(previous,hard_end):
    """A running worker can only extend on a new, fully verified observation before expiry."""
    if utc().timestamp()>=previous:return None
    try:stamp=(HOME/OBS).stat().st_mtime_ns
    except OSError:return None
    old=_last
    if not old:return None
    if stamp==old[2]:
        if not old[1]['eligible']:return None
        now=utc().timestamp()
        observed=old[1]['observed']
        if not 0<=now-observed<MAX_AGE or observed>=previous:return None
        new=min(hard_end,observed+MAX_AGE,meter_end(old[1]))
        return new if new>now else None
    # Do not block a worker's watchdog on network I/O. Refresh separately.
    return _refresh_async(previous,stamp)

_refresh_lock=threading.Lock()
_refresh_stamp=None
def _refresh_async(previous,stamp):
    global _refresh_stamp
    # Single flight, including across concurrent jobs.
    with _refresh_lock:
        if _refresh_stamp!=stamp:
            _refresh_stamp=stamp
            threading.Thread(target=status,daemon=True).start()
    return previous
