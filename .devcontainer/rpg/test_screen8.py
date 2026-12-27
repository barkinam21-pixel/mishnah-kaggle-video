"""Native rendering and pointer scale on a small desktop and a phone viewport."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from player import launch
from test_engine import scenario

def check(source,bridge):
    with TemporaryDirectory() as where:
        root=Path(where)
        game=root/'game'
        scenario(source,game)
        with launch(game,bridge,root/'profile',True) as page:
            page.locator('#prefs').click()
            for w,h in [(1024,520),(390,740),(740,390)]:
                page.set_viewport_size({'width':w,'height':h})
                page.wait_for_timeout(400)
                for _ in range(3):
                    page.eval_on_selector('#scale','b=>b.click()')
                    page.wait_for_timeout(150)
                    metrics=page.evaluate("""()=>{
                        const c=Graphics._canvas.getBoundingClientRect()
                        const p=document.querySelector('#hermesRPGControls').getBoundingClientRect()
                        return [c.x,c.y,c.right,c.bottom,p.left,p.right,
                            Graphics.pageToCanvasX(c.x+c.width/2)-Graphics.width/2,
                            Graphics.pageToCanvasY(c.y+c.height/2)-Graphics.height/2]
                    }""")
                    x,y,r,b,l,end,dx,dy=metrics
                    assert -1<=x<r<=w+1 and -1<=y<b<=h+1 and l>=0 and end<=w+1,metrics
                    assert max(abs(dx),abs(dy))<=3,metrics
                print('fit',w,h,flush=True)

if __name__=='__main__':
    check(Path(sys.argv[1]),Path(sys.argv[2]))
