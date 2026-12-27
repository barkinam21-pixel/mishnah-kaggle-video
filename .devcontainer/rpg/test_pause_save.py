"""Pause during native movement or a stationary reward, then reopen the profile."""
import json
import sys
import tempfile
from pathlib import Path

from player import launch, seed_profile
from test_engine import scenario, command, write


def run(source,plugin,move,journal=False,upgrade=False):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        game=root/'neutral'
        scenario(source,game)
        path=game/'data'/'Map001.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        npc=data['events'][1]
        npc.update(x=16 if move else 7,y=6)
        npc['pages']=npc['pages'][:2]
        npc['pages'][0]['list']=[command(126,1,0,0,1),command(121,1,1,0),command(230,6),command(0)]
        if journal:
            system_path=game/'data'/'System.json'
            system=json.loads(system_path.read_text(encoding='utf-8'))
            system['variables']=['','Quest Progress']
            write(system_path,system)
            npc['pages'][0]['list']=[command(122,1,1,0,0,3),command(230,6),command(0)]
        data['events']=[None,npc]
        write(path,data)
        profiles=root/'v7'/'profiles' if upgrade else root/'profile'
        with launch(game,plugin,profiles,True) as page:
            page.evaluate("""([move,journal])=>{
              function watch() {
                const r=hermesRPG.report()
                if (r.slot && (move ? $gamePlayer.isMoving() : journal ? $gameVariables.value(1)===3 : $gameParty.numItems($dataItems[1])===1)) {
                  window.interrupted=[$gamePlayer.x,$gamePlayer.y]
                  document.querySelector('#toggle').click()
                } else requestAnimationFrame(watch)
              }
              watch()
            }""",[move,journal])
            page.wait_for_function('window.interrupted && !hermesRPG.report().busy',timeout=80000)
            page.wait_for_timeout(850)
            state=page.evaluate("""() => {
                const saved=JSON.parse(localStorage.getItem('hermes-rpg-save-v1'))
                return [interrupted,[$gamePlayer.x,$gamePlayer.y],saved.position.slice(1),
                        saved.items,hermesRPG.report().running,hermesRPG.report().log.slice(-3)]
            }""")
            print(state,flush=True)
            assert not state[4] and state[1]==state[2]
            if journal:
                assert page.evaluate("""JSON.parse(localStorage.getItem('hermes-rpg-save-v1')).facts.vars[1]===3""")
            else: assert (state[1][0]>6 and not state[3]) if move else state[3]==[[1,1]]
        if upgrade:
            seed_profile(root/'v8',game)
            profiles=root/'v8'/'profiles'
        with launch(game,plugin,profiles,True) as page:
            page.wait_for_function("hermesRPG.report().log.some(e=>e.event==='load')",timeout=70000)
            if journal:
                assert page.evaluate('$gameVariables.value(1)===3')
                print('PASS stationary quest')
                return
            page.wait_for_function('!hermesRPG.report().running',timeout=90000)
            assert page.evaluate('$gameParty.numItems($dataItems[1])===1 && $gameSwitches.value(1)')
            assert not page.evaluate("hermesRPG.report().log.some(e=>e.event==='error'||e.event==='recover')")
            print('PASS', 'moving' if move else 'stationary')

if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]=='move',sys.argv[3] in ('journal','upgrade'),sys.argv[3]=='upgrade')
