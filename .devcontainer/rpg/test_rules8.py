import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from player import engine_rules

class PageRules(unittest.TestCase):
    def test_negative_thresholds_are_engine_specific(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/'js').mkdir()
            f=root/'js/rpg_objects.js'
            self.assertEqual(engine_rules(root),{})
            f.write_text("if(c.variableValue<0) return false")
            self.assertEqual(engine_rules(root),{})
            f.write_text("""if (c.variableValue < 0) {
                const n=Math.abs(c.variableValue)
                if(n !== $gameVariables.value(c.variableId))return false
            }""")
            self.assertTrue(engine_rules(root)['negativeExact'])

    def test_live2d_only_in_images(self):
        from player import asset,ORIGIN
        with TemporaryDirectory() as d:
            root=Path(d)
            for sub in ('img/l2d','data','save'):
                path=root/sub/'Model.moc3'
                path.parent.mkdir(parents=True)
                path.touch()
                self.assertEqual(asset(root,ORIGIN+'/'+sub+'/Model.moc3'),path if sub.startswith('img/') else None)
