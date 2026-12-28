"""Cross water and open a solid touch door on a disposable native MV or MZ map."""
import argparse
import json
import tempfile
from pathlib import Path
from test_engine import scenario, command, write
from player import launch

def crossing(source,plugin,mode):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        game=root/'game'
        scenario(source,game)
        data=game/'data'
        def read(name):
            return json.loads((data/(name+'.json')).read_text(encoding='utf-8-sig'))
        system=read('System')
        main=read('Map001')
        flags=read('Tilesets')[main['tilesetId']]['flags']
        mask=0x200 if mode=='boat' else 0x400 if mode=='ship' else 0
        water=next(i for i,f in enumerate(flags) if i>=2048 and f&15==15 and not f&(16|mask))
        for v in ('boat','ship','airship'):
            system[v].update(startMapId=1 if mode==v else 0,startX=7 if v=='airship' else 8,startY=6)
        write(data/'System.json',system)
        for y in range(main['height']):
            for x in range(8,12):
                main['data'][y*main['width']+x]=water
        door=main['events'][2]
        door.update(id=1,x=14,y=6)
        door['pages'][0]['priorityType']=1
        door['pages'][0]['conditions'].update(actorValid=True,actorId=1)
        main.update(events=[None,door])
        write(data/'Map001.json',main)
        write(data/'Map003.json',dict(main,events=[None]))
        with launch(game,plugin,root/'profiles',True) as page:
            page.on('pageerror',lambda e:print('engine',str(e)[:150],flush=True))
            try:
                page.wait_for_function('!hermesRPG.report().running || hermesRPG.report().maps[3]',timeout=75000)
            finally:
                report=page.evaluate('hermesRPG.report()')
                for row in report['log'][-18:]:
                    print(row,flush=True)
            assert report['maps'].get('3')
            assert [(e['operation'],e['type']) for e in report['log']
                    if e['event']=='vehicle']==[('board',mode),('land',mode)]
            assert page.evaluate('!$gamePlayer.isInVehicle()')
            assert not any(e['event']=='error' for e in report['log'])

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('game',type=Path)
    parser.add_argument('plugin',type=Path)
    parser.add_argument('--mode',choices=('boat','ship','airship'),default='boat')
    args=parser.parse_args()
    crossing(args.game,args.plugin,args.mode)
