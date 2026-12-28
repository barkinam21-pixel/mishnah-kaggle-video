"""Check predictive routing and mid-quest restore using only disposable neutral maps."""
import argparse
import copy
import json
from pathlib import Path
import tempfile
import time
from test_engine import scenario, command, write
from player import launch

def supply_maps(source,target):
    scenario(source,target)
    data=target/'data'
    main=json.loads((data/'Map001.json').read_text(encoding='utf8'))
    depot=json.loads((data/'Map003.json').read_text(encoding='utf8'))
    common=[None]
    def event_call(*commands):
        i=len(common)
        common.append(dict(id=i,name='Relay',trigger=0,switchId=1,list=[*commands,command(0)]))
        return command(117,i)
    def door(i,destination,x,y):
        e=copy.deepcopy(main['events'][2])
        e.update(id=i,x=x,y=y)
        e['pages'][0]['list']=[event_call(command(201,0,destination,6,6,2,0)),command(0)]
        return e
    client=copy.deepcopy(main['events'][1])
    client['pages']=[client['pages'][i] for i in (2,3)]
    client['pages'][0]['conditions']['switch1Valid']=False
    provider=copy.deepcopy(depot['events'][1])
    provider['pages']=provider['pages'][1:3]
    provider['pages'][0]['conditions']['switch1Valid']=False
    provider['pages'][0]['list']=[event_call(event_call(command(126,1,0,0,1))),command(0)]
    # The shortest walking distance leads into a dead end on both junctions.
    # Only the preflight data can distinguish the route before the first move.
    for n,events in [
        (1,[client,door(2,4,6,7),door(3,2,10,9)]),
        (2,[door(1,4,6,7),door(2,1,3,4),door(3,3,12,7)]),
        (3,[provider,door(2,2,5,9)]),
        (4,[])]:
        write(data/f'Map{n:03}.json',dict(main,events=[None,*events]))
    write(data/'CommonEvents.json',common)
    write(data/'MapInfos.json',[None]+[dict(id=i,name=f'Workshop {i}',parentId=0,order=i)
                                     for i in range(1,5)])

def drive(page,second,guard=lambda:None):
    until=time.monotonic()+190
    prior=0
    while time.monotonic()<until:
        page.wait_for_timeout(400)
        guard()
        report=page.evaluate('hermesRPG.report()')
        for e in report['log'][prior:]:
            if e['event'] in ('load','transfer','atlas','replan','pause','error'):
                print(e,flush=True)
        prior=len(report['log'])
        assert '4' not in report['maps'],report['maps']
        assert not any(e['event']=='error' for e in report['log'])
        saves=[e for e in report['log'] if e['event']=='save']
        if not second and saves and saves[-1]['items']==[[1,1]]:
            assert report['maps']=={'1':1,'2':1,'3':1}
            page.eval_on_selector('#toggle','b=>b.click()')
            page.wait_for_timeout(750)
            assert not page.evaluate('hermesRPG.report().running || __MV_AI_BRIDGE__.job()')
            print('checkpoint reached, paused',flush=True)
            return
        if second and saves and saves[-1]['items']==[] and report['facts']['flags'].get('2'):
            assert any(e['event']=='load' and e['items']==[[1,1]] for e in report['log'])
            assert page.evaluate('$gameMap.mapId()===1 && $gameParty.numItems($dataItems[1])===0 && $gameSwitches.value(2)')
            print('verified load, return and handoff',report['maps'],flush=True)
            return
        assert report['running'],report['log'][-3:]
    raise TimeoutError('Quest did not finish')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('game',type=Path)
    parser.add_argument('plugin',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        supply_maps(args.game,root/'neutral')
        for second in (False,True):
            with launch(root/'neutral',args.plugin,root/'profiles',True) as page:
                drive(page,second)
