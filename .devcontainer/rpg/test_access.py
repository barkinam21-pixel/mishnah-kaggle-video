"""Real engine dialogue and choice regressions using temporary neutral maps."""
import tempfile
import json
import sys
import time
from pathlib import Path
from player import launch
from test_engine import scenario,command,write

def check(source,plugin):
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        game=root/'neutral'
        scenario(source,game)
        path=game/'data'/'Map001.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        commands=data['events'][1]['pages'][0]['list']
        commands[1]['parameters'][0]='Accept this quest?'
        commands[:0]=[command(101,'',0,0,2,''),command(401,'Read this first.'),
                      command(101,'',0,0,2,''),command(401,r'Read this too.\^')]
        # A second prompt has the same safe-looking option but spends currency.
        commands[-1:]=[command(101,'',0,0,2,''),command(401,'Continue?'),
            command(102,['Continue','Back'],0,0,2,0),command(402,0,'Continue'),
            command(125,1,0,100,indent=1),command(0,indent=1),
            command(402,1,'Back'),command(0,indent=1),command(404),command(0)]
        write(path,data)
        with launch(game,plugin,root/'profiles',True) as page:
            page.on('pageerror',lambda e:print(e.stack[:440],flush=True))
            def report():
                return page.evaluate("hermesRPG.report().log")
            page.wait_for_function("SceneManager._scene?._messageWindow?.pause",timeout=90000)
            page.eval_on_selector('#toggle','b=>b.click()')
            page.wait_for_timeout(2100)
            assert page.evaluate('SceneManager._scene._messageWindow.pause && !hermesRPG.report().running')
            start=time.monotonic()
            page.eval_on_selector('#toggle','b=>b.click()')
            page.wait_for_function("hermesRPG.report().log.some(e=>e.event==='page')",timeout=30000)
            assert time.monotonic()-start>1.5
            for _ in range(65):
                page.wait_for_timeout(800)
                if not page.evaluate('hermesRPG.report().running'):break
            events=report()
            print(events[-12:],flush=True)
            assert page.evaluate('$gameSwitches.value(1) && $gameMessage.choices()[0]==="Continue"')
            assert sum(e['event']=='page' for e in events)==2,events
            assert [e['index'] for e in events if e['event']=='decision']==[1,None]
            assert not page.evaluate('hermesRPG.report().running')
            page.eval_on_selector('#prefs','b=>b.click()')
            page.select_option('#kind','avoid')
            page.eval_on_selector('#categories button:last-child','b=>b.click()')
            page.eval_on_selector('#acceptPref','b=>b.click()')
            assert page.input_value('#avoid')=='@battle'
            print('Verified pause, timed reading, routine decision, sensitive stop, accessible preferences')
if __name__=='__main__':
    check(Path(sys.argv[1]),Path(sys.argv[2]))
