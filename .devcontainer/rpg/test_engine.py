"""Exercise real installed engines in disposable copies, with original neutral test events."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import tempfile
import time

from player import launch, game_root

def write(file, data):
    file.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')

def command(code,*params,indent=0):
    return dict(code=code,parameters=list(params),indent=indent)

def scenario(source,target):
    source=game_root(source)
    if target.resolve().is_relative_to(source) or target.exists():
        raise ValueError('Need a fresh isolated scenario')
    for node in source.rglob('*'):
        if node.is_symlink() or getattr(node.lstat(),'st_file_attributes',0)&1024:
            raise ValueError('Use clean neutral engine files without links')
    shutil.copytree(source,target,ignore=shutil.ignore_patterns('save','.git','node_modules','*.exe','*.dll'))
    data=target/'data'
    system=json.loads((data/'System.json').read_text(encoding='utf-8-sig'))
    tilemap=json.loads((data/('Map%03d.json'%system['startMapId'])).read_text(encoding='utf-8-sig'))
    tile=tilemap['data'][system['startY']*tilemap['width']+system['startX']]
    system.update(startMapId=1,startX=6,startY=6)
    system['switches'][1:5]=['Courier accepted','Parcel delivered','Beacon lit','Courier complete']
    write(data/'System.json',system)
    write(data/'CommonEvents.json',[None])
    template=next(e for e in tilemap['events'] if e)['pages'][0]
    def page(commands=(),flag=0,item=0,trigger=0,solid=True):
        p=copy.deepcopy(template)
        p.update(conditions=dict(actorValid=False,switch1Valid=bool(flag),switch1Id=flag,
                  switch2Valid=False,itemValid=bool(item),itemId=item,variableValid=False,selfSwitchValid=False),
                 directionFix=False,priorityType=int(solid),through=False,moveType=0,trigger=trigger,
                 image=dict(tileId=0,characterName='',characterIndex=0,direction=2,pattern=1),
                 list=list(commands)+[command(0)])
        return p
    def event(i,x,y,*pages):
        return dict(id=i,name='Test'+str(i),note='',x=x,y=y,pages=pages)
    def say(text):
        return [command(101,'',0,0,2,''),command(401,text)]
    def setflag(n):
        return command(121,n,n,0)
    def exit_to(n):
        return page([command(201,0,n,6,6,2,0)],trigger=1,solid=False)
    def mapfile(n,events):
        base=dict(tilemap,width=20,height=16,scrollType=0,encounterList=[],autoplayBgm=False,
                  autoplayBgs=False,parallaxName='',note='',displayName='Workshop',events=[None]+events,
                  data=[tile]*320+[0]*1600)
        write(data/('Map%03d.json'%n),base)
    mapfile(1,[
        event(1,9,6,
              page([*say('Deliver the parcel from the depot.'),command(102,['Decline','Accept'],0,0,2,0),
                    command(402,0,'Decline'),command(0,indent=1),command(402,1,'Accept'),
                    command(121,1,1,0,indent=1),command(0,indent=1),command(404)]),
              page([],flag=1),page([*say('Delivery received. Light the beacon.'),command(126,1,1,0,1),setflag(2)],flag=1,item=1),
              page([],flag=2),page([*say('The beacon is visible. Mission complete.'),setflag(4)],flag=3),page([],flag=4)),
        event(2,4,9,exit_to(3),page([],flag=4)),
        # Inaccessible interaction. Its failure must not stop other tasks.
        event(3,16,8,page([setflag(5)])),
        *(event(i,x,y,page()) for i,(x,y) in enumerate([(15,8),(16,7),(16,9),(17,8)],4))])
    mapfile(3,[
        event(1,11,6,page(),page([command(126,1,0,0,1),*say('Parcel collected.')],flag=1),
              page([],item=1),page([],flag=2)),
        event(2,9,10,page(),page([*say('Beacon lit.'),setflag(3)],flag=2),page([],flag=3)),
        event(3,3,5,exit_to(1))])

def exercise(source,plugin):
    with tempfile.TemporaryDirectory() as d:
        base=Path(d)
        target=base/'game'
        scenario(source,target)
        profile=base/'profiles'
        with launch(target,plugin,profile,True) as page:
            page.on('pageerror',lambda e:print('error',e.name,flush=True))
            page.locator('#prefs').click()
            page.locator('#prefer').fill('Accept')
            page.locator('#toggle').click()
            # Stop and resume while a real bridge command is outstanding.
            page.wait_for_function("hermesRPG.report().busy && __MV_AI_BRIDGE__.job()==='talk_to'",timeout=90000)
            page.locator('#toggle').click()
            page.wait_for_timeout(700)
            assert not page.evaluate('hermesRPG.report().running || __MV_AI_BRIDGE__.job()')
            page.locator('#toggle').click()
            previous=0
            deadline=time.monotonic()+300
            while time.monotonic()<deadline:
                page.wait_for_timeout(400)
                r=page.evaluate('hermesRPG.report()')
                for row in r['log'][previous:]:
                    print(json.dumps(row,ensure_ascii=False),flush=True)
                previous=len(r['log'])
                if not r['running']: break
            assert not r['running'] and not any(row['event']=='error' for row in r['log'])
            assert page.evaluate('[1,2,3,4,5].map(i=>$gameSwitches.value(i))')==[True]*4+[False],r['facts']
            assert page.evaluate('$gameParty.numItems($dataItems[1])')==0
            assert any(row['event']=='replan' for row in r['log'])
            assert sum(row['event']=='transfer' for row in r['log'])>=4
            assert any(row.get('action')=='select' and row['status']=='done' for row in r['log'])
        with launch(target,plugin,profile,True) as page:
            page.wait_for_function("hermesRPG.report().log.some(e=>e.event==='load')",timeout=60000)
            page.on('pageerror',lambda e:print('restore error',e.name,flush=True))
            for _ in range(25):
                page.wait_for_timeout(2000)
                restored=page.evaluate('hermesRPG.report()')
                print('restoring',restored['log'][-1],page.evaluate('__MV_AI_BRIDGE__.state()?.scene'),flush=True)
                if not restored['running']:break
            assert not restored['running'] and not any(row['event']=='error' for row in restored['log'])
            assert page.evaluate('$gameSwitches.value(4) && $gameMap.mapId()===1')
            print('Verified delivery, beacon, return, recovery, save and restore',flush=True)


def damaged_snapshot(source,plugin):
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        target=root/'neutral'
        scenario(source,target)
        with launch(target,plugin,root/'profiles',True) as page:
            # Routine acceptance is now automatic. Test a deliberate one-use
            # decision without silently converting it into a saved preference.
            page.eval_on_selector('#prefs','b=>b.click()')
            page.eval_on_selector('#auto','b=>{if(b.checked)b.click()}')
            page.eval_on_selector('#toggle','b=>b.click()')
            page.wait_for_function("document.querySelector('#suggestions button')!==null",timeout=80000)
            page.get_by_role('button',name='Accept',exact=True).click()
            page.wait_for_function("hermesRPG.report().log.some(e=>e.event==='save' && e.items.length>0)",timeout=90000)
            assert page.evaluate("!JSON.parse(localStorage.getItem('hermes-rpg-preferences-v1')||'{}').prefer")
            print('one use, not persisted, item collected', flush=True)
            page.locator('#toggle').click()
            page.wait_for_timeout(700)
            assert not page.evaluate('hermesRPG.report().running')
            page.evaluate("()=>{const k='hermes-rpg-save-v1';const x=JSON.parse(localStorage.getItem(k)); x.position=[-1,-1,-1];localStorage.setItem(k,JSON.stringify(x))}")
        with launch(target,plugin,root/'profiles',True) as page:
            page.wait_for_function("hermesRPG.report().log.some(e=>e.reason==='previous_save')",timeout=50000)
            page.wait_for_function("hermesRPG.report().facts?.flags[2]===true",timeout=90000)
            print('recovered from invalid latest snapshot and completed handoff',flush=True)

def door_counter(source,plugin):
    # Every transfer increments a variable. Only the third crossing opens
    # a quest page. Subsequent crossings alone must never reset loop limits.
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        game=root/'neutral'
        scenario(source,game)
        for n,door_id in [(1,2),(3,3)]:
            path=game/'data'/('Map%03d.json'%n)
            data=json.loads(path.read_text(encoding='utf-8'))
            door=data['events'][door_id]
            door['id']=1
            door['pages']=door['pages'][:1]
            door['pages'][0]['list'].insert(0,command(122,1,1,1,0,1))
            if n==1:
                door['pages'][0].update(trigger=0,priorityType=1)
            npc=data['events'][2]
            data['events']=[None,door]
            if n==3:
                npc['pages'][1]['conditions'].update(switch1Valid=False,variableValid=True,
                                                   variableId=1,variableValue=3)
                data['events'].append(npc)
            if (game/'js'/'rmmz_core.js').is_file():
                # A parallel clock keeps ticking while the door is being planned.
                clock=copy.deepcopy(door)
                clock.update(id=len(data['events']),x=1,y=1)
                clock['pages'][0].update(priorityType=0,trigger=4,
                    list=[command(122,2,2,1,0,1),command(230,2),command(0)])
                data['events'].append(clock)
            write(path,data)
        with launch(game,plugin,root/'profiles',True) as page:
            page.on('pageerror',lambda e:print('engine error',e.name,e.message[:120],flush=True))
            for _ in range(45):
                page.wait_for_timeout(3000)
                status=page.evaluate('''() => {
                    const r=hermesRPG.report()
                    return [r.running,r.log.slice(-2),window.$gameVariables?.value(1),
                            window.$gameVariables?.value(2),__MV_AI_BRIDGE__.job()]
                }''')
                print(status,flush=True)
                if not status[0] or (status[2] or 0)>8:break
            r=page.evaluate('hermesRPG.report()')
            print('counter',r['facts'],r['maps'],r['log'][-1],flush=True)
            assert not r['running'] and r['log'][-1]['message'].startswith('אין יעד חדש')
            assert r['facts']['flags']['3'] and 3<=r['facts']['vars']['1']<=8
            if (game/'js'/'rmmz_core.js').is_file():
                assert r['facts']['vars']['2']>8
            assert not any(row['event']=='error' for row in r['log'])

        if (game/'js'/'rmmz_core.js').is_file():
            with launch(game,plugin,root/'profiles',True) as page:
                page.wait_for_function("hermesRPG.report().log.some(e=>e.event==='load')",timeout=45000)
                restored=page.evaluate('hermesRPG.report()')
                assert not any(e['event']=='recover' for e in restored['log'])
                assert restored['facts']['flags']['3']
                print('latest save restored while parallel event was active',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('game',type=Path)
    parser.add_argument('plugin',type=Path)
    parser.add_argument('--damaged',action='store_true')
    parser.add_argument('--counter',action='store_true')
    args=parser.parse_args()
    (door_counter if args.counter else damaged_snapshot if args.damaged else exercise)(args.game,args.plugin)
