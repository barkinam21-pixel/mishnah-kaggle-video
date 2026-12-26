"""Test a plugin-style command window with native MV/MZ handlers."""
import sys
import tempfile
from pathlib import Path
from player import launch
from test_engine import scenario


def run(game,plugin):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        scenario(game,root/'game')
        with launch(root/'game',plugin,root/'profile',True) as page:
            page.wait_for_function("hermesRPG.report().slot && $gamePlayer.canMove()",timeout=80000)
            page.evaluate("""() => {
                const scene=SceneManager._scene
                class Window_Destinations extends Window_Command {
                    makeCommandList() {
                        this.addCommand('Go upstairs','go')
                        this.addCommand('Locked','closed',false)
                    }
                }
                const w=window.extra=Utils.RPGMAKER_NAME==='MZ'?
                    new Window_Destinations(new Rectangle(20,100,300,180)):
                    new Window_Destinations(20,100)
                window.trips=0
                w.setHandler('go',()=>{window.trips++;w.deactivate();w.close()})
                scene.addWindow(w)
                w.activate()
                const other=window.extra2=Utils.RPGMAKER_NAME==='MZ'?
                    new Window_Destinations(new Rectangle(320,100,300,180)):
                    new Window_Destinations(320,100)
                other.setHandler('go',()=>{window.trips++})
                scene.addWindow(other)
                other.activate()
            }""")
            page.wait_for_function('!hermesRPG.report().running',timeout=12000)
            assert page.locator('#suggestions button').count()==0
            assert page.evaluate('!trips && extra.active && extra2.active')
            page.evaluate("extra2.deactivate();extra2.close();document.querySelector('#toggle').click()")
            button=page.locator('#suggestions button',has_text='Go upstairs')
            button.wait_for(timeout=12000)
            assert not page.evaluate('hermesRPG.report().running || trips')
            assert page.locator('#suggestions button').count()==1
            # A replaced command with the same name must be rejected.
            page.evaluate("extra._list[0]={...extra._list[0]}")
            button.evaluate('b=>b.click()')
            assert not page.evaluate('trips || hermesRPG.report().running')
            page.eval_on_selector('#toggle','b=>b.click()')
            button.wait_for(timeout=12000)
            button.evaluate('b=>{b.click();b.click()}')
            assert page.evaluate('trips===1 && hermesRPG.report().running')
            print('PASS - confirmed current plugin command once, ignored disabled and stale choices')

if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
