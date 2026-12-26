import os
import tempfile
import unittest
from pathlib import Path

from player import asset, ORIGIN


def can_symlink():
    # Windows needs developer mode or admin for symlinks. Without it the
    # symlink-rejection checks cannot be built, but everything else still runs.
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d) / 'link'
        try:
            probe.symlink_to(Path(d))
            return True
        except (OSError, NotImplementedError):
            return False


SYMLINKS = can_symlink()


class Boundaries(unittest.TestCase):
    def test_serve_game_resources_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for path in ['index.html','js/main.js','data/Map001.json','save/save1.json',
                         'js/sensitive.txt','js/tmp/file.json','img/Test File.png']:
                (root/path).parent.mkdir(exist_ok=True, parents=True)
                (root/path).write_text('sample')
            for path in ('index.html','js/main.js','data/Map001.json','img/Test%20File.png'):
                self.assertIsNotNone(asset(root, ORIGIN+'/'+path))
            for path in ('/save/save1.json', '/data/../save/save1.json', '/js/%2e%2e/save/save1.json',
                         '/js/sensitive.txt','/data/%5c..%5csave%5csave1.json','/js/main.js:main.js'):
                self.assertIsNone(asset(root, ORIGIN+path))
            self.assertIsNone(asset(root,'https://attacker.invalid/js/main.js'))
            if SYMLINKS:
                (root/'js/ref').symlink_to(root/'save', target_is_directory=True)
                self.assertIsNone(asset(root, ORIGIN+'/js/ref/save1.json'))
            else:
                print('skip symlink rejection: no symlink privilege on this machine')
            try:
                (root/'js/duplicate.js').hardlink_to(root/'save/save1.json')
                self.assertIsNone(asset(root, ORIGIN+'/js/duplicate.js'))
            except OSError:
                print('skip hardlink rejection: unsupported on this volume')


class Preflight(unittest.TestCase):
    def test_only_routes_no_dialogue_scripts_or_linked_maps(self):
        from player import catalog
        import json
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            data=root/'data'
            data.mkdir()
            (data/'MapInfos.json').write_text('[null, {"id":1}, {"id":2}, {"id":3}]')
            def cmd(code,args):
                return dict(code=code,indent=0,parameters=args)
            door=dict(trigger=1,conditions={},list=[
                cmd(201,[0,4,6,9]),cmd(401,['secret']),cmd(355,['secret'])])
            payload=json.dumps(dict(events=[None,dict(id=1,pages=[door])]))
            (data/'Map001.json').write_text(payload)
            (data/'Map002.json').write_text('malformed')
            (root/'other.json').write_text(payload)
            if SYMLINKS:
                (data/'Map003.json').symlink_to(root/'other.json')
            else:
                print('skip linked map rejection: no symlink privilege on this machine')
            plan=catalog(root)
            self.assertEqual(list(plan),['1'])
            self.assertNotIn('secret',json.dumps(plan))
            self.assertEqual(plan['1'][0]['pages'][0]['list'][0],cmd(201,[0,4,6,9]))


class Launcher(unittest.TestCase):
    def test_valid_resume_and_legacy_isolation(self):
        from player import last_game
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            private = root/'v6'
            private.mkdir()
            valid = root/'משחק נייטרלי'/'www'
            for name in ('index.html','data/System.json','js/rmmz_core.js'):
                (valid/name).parent.mkdir(parents=True,exist_ok=True)
                (valid/name).touch()
            legacy = root/'last-game.txt'
            legacy.write_text(str(valid.parent),encoding='utf-8')
            self.assertEqual(last_game(private), valid.parent)
            fresh = private/'last-game.txt'
            for bad in (b'../relative',bytes([255]),b'no-game',b''):
                fresh.write_bytes(bad)
                self.assertIsNone(last_game(private))
            fresh.write_text(str(valid),encoding='utf-8')
            self.assertEqual(last_game(private), valid)
            self.assertEqual(legacy.read_text(encoding='utf-8'), str(valid.parent))

    def test_double_launch_and_reopen(self):
        from player import instance_lock
        with tempfile.TemporaryDirectory() as path:
            with instance_lock(Path(path)) as ok:
                self.assertTrue(ok)
                with instance_lock(Path(path)) as again:
                    self.assertFalse(again)
            with instance_lock(Path(path)) as ok:
                self.assertTrue(ok)


if __name__ == '__main__':
    unittest.main()
