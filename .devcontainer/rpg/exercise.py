"""Headless run of an installed game in throwaway browser storage. Logs no dialogue."""
import argparse
from pathlib import Path
import tempfile
import time
import json
from player import launch


def run(args, folder, seconds):
    report = {'log':[]}
    with launch(args.game, args.plugin, folder, headless=True) as page:
        page.on('pageerror', lambda error: print('page error', error.name, flush=True))
        if args.prefer:
            page.locator('#prefs').click()
            page.locator('#prefer').fill('|'.join(args.prefer))
            page.locator('#toggle').click()
        deadline = time.monotonic() + seconds
        prior = 0
        while time.monotonic() < deadline:
            page.wait_for_timeout(750)
            report = page.evaluate('hermesRPG.report()')
            for row in report['log'][prior:]:
                print(json.dumps(row,ensure_ascii=False), flush=True)
            prior = len(report['log'])
            if not report['running']:
                break
        print('end',page.evaluate('''() => {
            const s = __MV_AI_BRIDGE__.state()
            return [s.scene, s.map?.id, s.player?.x, s.player?.y, s.settled, s.message?.waiting_for, __MV_AI_BRIDGE__.job()]
        }'''),flush=True)
        if report['running']:
            page.locator('#toggle').click()
            page.wait_for_timeout(500)
            assert not page.evaluate('hermesRPG.report().running')
    return report['log']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path)
    parser.add_argument('plugin', type=Path)
    parser.add_argument('--seconds', type=int, default=90)
    parser.add_argument('--prefer', action='append')
    parser.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        records = run(args,Path(folder),args.seconds)
        if args.restore:
            last = [x for x in records if x['event']=='save'][-1]
            records = run(args,Path(folder),30)
            loaded = [x for x in records if x['event']=='load'][0]
            assert {**last,'event':'load'} == loaded
            assert any(x['event']=='action' and x['status']=='done' for x in records)
            print('restore and continued play verified')
