"""One-hour native MV/MZ soak with read-only observations of disposable quest maps."""
import argparse
import copy
import json
import tempfile
import time
from pathlib import Path

from player import launch
from test_engine import command, scenario, write


def chain(source, game, count=440):
    scenario(source, game)
    data = game/'data'
    first = json.loads((data/'Map001.json').read_text(encoding='utf-8'))
    system = json.loads((data/'System.json').read_text(encoding='utf-8'))
    system['switches'] = [''] + [f'Checkpoint {i}' for i in range(1, count+1)]
    write(data/'System.json',system)
    write(data/'MapInfos.json',[None]+[dict(id=i, name=f'Post {i}', order=i, parentId=0)
                                       for i in range(1,count+1)])
    for i in range(1,count+1):
        contact, exit_event = copy.deepcopy(first['events'][1:3])
        contact.update(x=9+i%4, y=5+i%3)
        contact['pages'] = contact['pages'][:2]
        active, spent = contact['pages']
        speaker = 'Mira' if i%2 else 'David'
        active['list'] = [
            command(101,'',0,0,2,''),command(401,f'{speaker}: Continue the delivery quest at post {i}?'),
            command(102,['Back','Continue'],0,0,2,0),
            command(402,0,'Back'),command(0,indent=1),command(402,1,'Continue'),
            command(121,i,i,0,indent=1),command(0,indent=1),command(404),command(0)]
        spent['conditions']['switch1Id'] = i
        exit_event.update(x=3+i%2,y=9+i%4)
        exit_event['pages'] = exit_event['pages'][:1]
        door = exit_event['pages'][0]
        door['conditions'].update(switch1Valid=True,switch1Id=i)
        door['list'][0].update(parameters=[0,i+1,6,6,2,0])
        events = [None,contact] + ([exit_event] if i<count else [])
        write(data/f'Map{i:03}.json',dict(first,events=events))


def run(source,plugin,seconds):
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        game=root/'neutral'
        chain(source,game)
        with launch(game,plugin,root/'profile',True) as page:
            errors=[]
            page.on('pageerror',lambda error:errors.append(error.name))
            start=last_change=time.monotonic()
            last_report=-60
            previous=0
            max_idle=0
            while True:
                page.wait_for_timeout(3000)
                elapsed=time.monotonic()-start
                metrics=page.evaluate("""() => {
                    const r=hermesRPG.report()
                    return {running:r.running,steps:r.steps,slot:r.slot,
                        map:window.$gameMap?.mapId(),completed:window.$gameSwitches?._data.filter(Boolean).length||0,
                        revisits:Object.values(r.maps).filter(x=>x>1).length,
                        heap:performance.memory?.usedJSHeapSize,last:r.log.at(-1)}
                }""")
                now=time.monotonic()
                max_idle=max(max_idle,now-last_change)
                if metrics['completed']>previous:
                    previous=metrics['completed']
                    last_change=now
                if elapsed-last_report>=60 or elapsed>=seconds or not metrics['running']:
                    print(json.dumps(dict(metrics,seconds=round(elapsed,1),max_idle=round(max_idle,1))),flush=True)
                    last_report=elapsed
                assert not errors and metrics['running'] and not metrics['revisits'],(errors,metrics)
                assert now-last_change < 120,metrics
                if elapsed>=seconds:
                    assert previous>=int(seconds//120) and metrics['slot']
                    print('PASS',flush=True)
                    return


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('plugin',type=Path)
    parser.add_argument('--seconds',type=int,default=3600)
    args=parser.parse_args()
    run(args.source,args.plugin,args.seconds)
