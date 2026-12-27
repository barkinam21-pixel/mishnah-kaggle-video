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
