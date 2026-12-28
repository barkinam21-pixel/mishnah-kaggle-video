"""End-to-end MV/MZ courier quest, split across two real browser sessions."""
import argparse
from collections import Counter
import copy
import json
from pathlib import Path
import sys
import tempfile
import time

from player import launch
from test_engine import command, scenario, write


LINES = [
    "Mira: Accept this delivery quest?",
    "David: Here is the parcel.",
    "Mira: Thank you. Light the beacon.",
    "David: The beacon is lit.",
    "Mira: I see it. Mission complete.",
]


def build(source, game):
    scenario(source, game)
    for number, pages in [(1, [(1, 0, 0), (1, 2, 2), (1, 4, 4)]),
                          (3, [(1, 1, 1), (2, 1, 3)])]:
        path = game / 'data' / f'Map{number:03}.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        events = data['events']
        for event, page, line in pages:
            commands = events[event]['pages'][page]['list']
            next(c for c in commands if c['code'] == 401)['parameters'][0] = LINES[line]
        if number == 1:
            # An intermediate toll-free passage has two distinct exits.
            # The player must choose between onward travel and backtracking.
            passage = copy.deepcopy(data)
            entrance = data['events'][2]
            entrance['pages'][0]['list'][0]['parameters'][1]=2
            out = copy.deepcopy(passage['events'][2])
            back = copy.deepcopy(out)
            back.update(id=1,x=7,y=9)
            back['pages'][0]['list'][0]['parameters'][1]=1
            passage.update(events=[None,back,out])
            write(game / 'data' / 'Map002.json',passage)
            # An inaccessible supply cache offers the parcel before acceptance.
            # After acceptance only the actual supplier at the depot can help.
            cache = events[3]['pages']
            cache[0]['list'].insert(0, command(126, 1, 0, 0, 1))
            cache.append(events[1]['pages'][1])
        else:
            data['events'][3]['pages'][0]['list'][0]['parameters'][1]=2
        write(path, data)
    write(game / 'data' / 'MapInfos.json', [None, dict(id=1, name='Tower'), dict(id=2, name='Passage'),
                                          dict(id=3, name='Depot')])


# Observe the actual message windows (including the choice prompt) independently
# of runner logs. A missing, repeated or out-of-order page must fail the test.
MONITOR = """() => {
    const messages = window.testMessages = [];
    const proto = Window_Message.prototype;
    const start = proto.startMessage, end = proto.terminateMessage;
    proto.startMessage = function() {
        messages.push({text:$gameMessage.allText(), map:$gameMap.mapId(),
                       at:Math.round(performance.now())});
        return start.apply(this, arguments);
    };
    proto.terminateMessage = function() {
        const last = messages.at(-1);
        if (last) last.ms = Math.round(performance.now()) - last.at;
        return end.apply(this, arguments);
    };
}"""


def emit(**values):
    print(json.dumps(values, ensure_ascii=True), flush=True)


def drive(page, resume):
    errors = []
    page.on('pageerror', lambda e: errors.append(e.name))
    page.evaluate(MONITOR)
    # Slow software-rendered frames compete with a simultaneous endurance
    # run. Bound both total runtime and time without a completed action.
    last_change = time.monotonic()
    deadline = last_change + 480
    previous = -1
    diagnosed = False
    while time.monotonic() < deadline:
        page.wait_for_timeout(150)
        report = page.evaluate("""resume => {
            const r = hermesRPG.report();
            // Pause deliberately *after* an additional movement. On resume
            // the first leg must not repeat that already completed walk.
            const parcel=r.log.findIndex(e=>e.event==='save' && e.map===3 && e.items.length);
            if (!resume && r.running && parcel>=0 &&
                r.log.slice(parcel+1).some(e=>e.action==='walk' && e.status==='done') &&
                __MV_AI_BRIDGE__.state().settled && !__MV_AI_BRIDGE__.job())
                document.querySelector('#toggle').click();
            // After delivery the completed fixture has no legal actions.
            // Require two observations separated by backoff while still running.
            if (resume && r.running && window.$gameSwitches?.value(4) &&
                r.monitor?.phase==='RECOVER' && r.monitor.delay>=1500 &&
                r.log.filter(e=>e.reason==='no_legal_target').length>=2 && !r.busy)
                document.querySelector('#toggle').click();
            return r;
        }""", resume)
        log = report['log']
        if report['steps']!=previous:
            previous=report['steps']
            last_change=time.monotonic()
        if not diagnosed and resume and report['running'] and report['monitor']['phase']=='RECOVER' and report['monitor']['delay']>=1500:
            flags=page.evaluate('() => [1,2,3,4,5].map(i=>$gameSwitches.value(i))')
            if not flags[3]:
                diagnosed=True
                emit(stalled=flags, recent=[e for e in log if e['event'] in ['plan','outcome','transfer','replan']][-14:])
        if time.monotonic()-last_change>90:
            raise TimeoutError(ascii(log[-6:]))
        assert not errors and len(log) < 190 and report['steps'] < 60, ascii((errors, log[-6:]))
        if not report['running'] and not report['busy']:
            break
    else:
        raise TimeoutError(ascii(log[-6:]))

    state = page.evaluate("""() => ({
        engine: Utils.RPGMAKER_NAME, messages:testMessages,
        flags:[1,2,3,4,5].map(i=>$gameSwitches.value(i)),
        parcel:$gameParty.numItems($dataItems[1]), map:$gameMap.mapId(),
        tiles:$gameParty.steps(), job:__MV_AI_BRIDGE__.job(),
        heap_bytes:performance.memory?.usedJSHeapSize
    })""")
    emit(session='restore' if resume else 'start', **state, steps=report['steps'],
         narration=[e for e in log if e['event'] == 'reading'], last=log[-3:])
    if resume:
        assert len([e for e in log if e.get('reason')=='no_legal_target'])>=2
        assert report['monitor']['delay']>=1500
    assert not state['job'] and not any(e['event'] == 'error' for e in log), [e for e in log if e['event']=='error']
    assert state['flags'] == [True, resume, resume, resume, False]
    assert (state['map'], state['parcel']) == ((1, 0) if resume else (3, 1))
    return state, log


def check(game, plugin):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        target = root / 'neutral'
        build(game, target)
        start = time.monotonic()
        with launch(target, plugin, root / 'profiles', True) as page:
            first, before = drive(page, False)
        split = time.monotonic()
        with launch(target, plugin, root / 'profiles', True) as page:
            second, after = drive(page, True)
        end = time.monotonic()

    log = before + after
    actions = [e for e in log if e['event'] == 'action']
    path = [(e['from'], e['to']) for e in log if e['event'] == 'transfer']
    narration = [e for e in log if e['event'] == 'reading']
    readings = [e['outcome'] for e in narration]
    spoken = [e for e in narration if e['outcome'] == 'spoken']
    messages = first['messages'] + second['messages']
    text = [m['text'] for m in messages]
    duplicate = list((Counter(text) - Counter(LINES)).elements())
    skipped = list((Counter(LINES) - Counter(text)).elements())
    repeated = sum(a == b for a, b in zip(actions, actions[1:]))
    replans = [e for e in log if e['event'] == 'replan']
    emit(seconds=round(end-start, 2), before_close_s=round(split-start, 2),
         after_reopen_s=round(end-split, 2), actions=Counter(e['action'] for e in actions),
         statuses=Counter(e['status'] for e in actions), consecutive_repeats=repeated,
         transfers=path, replans=replans, readings=Counter(readings),
         voices=Counter(e['voice'] for e in spoken),
         speech_ms=sum(e['ms'] for e in spoken), reading_ms=sum(e['ms'] for e in narration),
         duplicates=duplicate, skipped=skipped)
    assert text == LINES and all(m.get('ms', 0) > 0 for m in messages)
    assert [m['map'] for m in messages] == [1, 3, 1, 3, 1]
    assert len(readings) == len(LINES) and set(readings) <= {'timed', 'spoken'}
    assert sum(e['event'] == 'page' for e in log) == len(LINES) - 1
    assert [e['index'] for e in log if e['event'] == 'decision'] == [1]
    assert sum(e['action'] == 'select' for e in actions) == 1
    assert not repeated and path == [(1, 2), (2, 3), (3, 2), (2, 1)] * 2
    assert len(replans) == 1 and replans[0]['map'] == 1 and replans[0]['id'] == 3
    assert replans[0]['reason'] in ('unreachable', 'unreachable_with_avoidance')
    assert replans[0] in before and before.index(replans[0]) < next(
        i for i, e in enumerate(before) if e['event'] == 'transfer')
    save = next(e for e in reversed(before) if e['event'] == 'save')
    loads = [e for e in after if e['event'] == 'load']
    assert save['steps'] == next(e['steps'] for e in after if e['event']=='load')
    assert sum(e['event']=='save' and e['items']==[[1,1]] for e in before)>=2
    assert save['items'] == [[1, 1]] and loads == [dict(save, event='load')]
    assert second['tiles'] > first['tiles'] > 0
    assert any(e['event'] == 'save' and e['map'] == 1 and not e['items'] for e in after)
    emit(result='PASS', engine=second['engine'])


if __name__ == '__main__':
    sys.stderr.reconfigure(encoding='ascii', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    parser.add_argument('plugin', type=Path)
    args = parser.parse_args()
    check(args.game, args.plugin)
