import tempfile
import unittest
from pathlib import Path

from player import asset, ORIGIN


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
            (root/'js/ref').symlink_to(root/'save', target_is_directory=True)
            self.assertIsNone(asset(root, ORIGIN+'/js/ref/save1.json'))
            (root/'js/duplicate.js').hardlink_to(root/'save/save1.json')
            self.assertIsNone(asset(root, ORIGIN+'/js/duplicate.js'))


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
            (data/'Map003.json').symlink_to(root/'other.json')
            plan=catalog(root)
            self.assertEqual(list(plan),['1'])
            self.assertNotIn('secret',json.dumps(plan))
            self.assertEqual(plan['1'][0]['pages'][0]['list'][0],cmd(201,[0,4,6,9]))


if __name__ == '__main__':
    unittest.main()
