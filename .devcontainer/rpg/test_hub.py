"""A repeating conversation in native MV/MZ, followed by a sensitive choice."""
import copy
import json
import sys
import tempfile
from pathlib import Path
from player import launch
from test_engine import scenario, command as cmd, write


def run(source,plugin):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        game=root/'neutral'
        scenario(source,game)
        path=game/'data'/'Map001.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        settings=game/'data'/'System.json'
        system=json.loads(settings.read_text(encoding='utf-8'))
        system['variables']=['','Purity']
        write(settings,system)
        npc=data['events'][1]
        data['events']=[None,npc]
        npc['pages']=npc['pages'][:1]
        npc['pages'][0]['list']=[
            cmd(118,'hub'),cmd(102,['Talk','Play','Ask the guide','Speak with Mira','Back'],0,0,2,0),
            cmd(402,0,'Talk'),cmd(121,1,1,0,indent=1),cmd(0,indent=1),
            cmd(402,1,'Play'),cmd(121,2,2,0,indent=1),cmd(0,indent=1),
            cmd(402,2,'Ask the guide'),cmd(0,indent=1),
            cmd(402,3,'Speak with Mira'),cmd(0,indent=1),
            cmd(402,4,'Back'),cmd(115,indent=1),cmd(0,indent=1),
            cmd(404),cmd(119,'hub'),cmd(0)]
        gate=copy.deepcopy(npc)
        gate.update(id=2,x=12,y=10)
        gate['pages'][0]['conditions'].update(switch1Valid=True,switch1Id=2)
        gate['pages'][0]['list']=[
            cmd(102,['Continue','Back'],0,0,2,0),cmd(402,0,'Continue'),
            cmd(122,1,1,2,0,1,indent=1),cmd(0,indent=1),
            cmd(402,1,'Back'),cmd(0,indent=1),cmd(404),cmd(0)]
        data['events'].append(gate)
        write(path,data)
        with launch(game,plugin,root/'profiles',True) as page:
            page.wait_for_function('!hermesRPG.report().running',timeout=105000)
            report=page.evaluate('hermesRPG.report()')
            choices=[e for e in report['log'] if e['event']=='decision']
            print(choices,flush=True)
            # Play unlocks the other NPC via switch 2, outranking generic talk.
            assert [e['index'] for e in choices]==[1,0,2,3,4,None],report['log'][-6:]
            assert 'Purity' in choices[-1]['reason']
            assert page.evaluate('$gameSwitches.value(1)&&$gameSwitches.value(2)&&$gameVariables.value(1)===0')
            print('PASS')

if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
