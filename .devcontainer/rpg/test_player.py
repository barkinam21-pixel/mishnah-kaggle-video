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


if __name__ == '__main__':
    unittest.main()
