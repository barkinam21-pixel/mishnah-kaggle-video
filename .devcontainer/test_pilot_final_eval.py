"""Acceptance checks for the paired evaluator. No external requests."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import pilot_final_eval as e


class FinalEval(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_no_success_from_claims_or_wrong_outputs(self):
        for task in e.TASKS:
            with self.subTest(task=task):
                self.assertFalse(e.correct(task, 'done', 'מוכן', self.root))
        (self.root / 'result.json').write_text('{"total": 24}')
        self.assertFalse(e.correct('repair', 'done', 'result.json', self.root))

    def test_research_requires_both_sources_and_no_invented_links(self):
        reply = 'CPython Rust ' + ' '.join(e.URLS)
        self.assertTrue(e.correct('compare', 'done', reply, self.root))
        for bad in ['CPython Rust ' + e.URLS[0], reply + ' https://example.invalid', ' '.join(e.URLS)]:
            self.assertFalse(e.correct('compare', 'done', bad, self.root))
        self.assertFalse(e.correct('compare', 'partial', reply, self.root))

    def test_code_requires_exact_source_not_just_valid_python(self):
        with zipfile.ZipFile(self.root / 'calc.zip', 'w') as z:
            z.writestr('calc.py', 'def total(a,b): return a-b')
        self.assertFalse(e.correct('code', 'done', 'calc.zip', self.root))

    def test_failed_or_incomplete_pairs_cannot_make_a_faster_run(self):
        before = {task: dict(ok=True, ms=1, calls=1) for task in e.TASKS}
        after = {**before, 'repair': dict(ok=False, ms=.1, calls=1)}
        result = e.compare([before], [after])
        self.assertFalse(result['all_candidate_tasks_passed'])
        self.assertNotIn('repair', result['matched_tasks'])
        self.assertEqual(result['matched_total_median_ms'], [len(e.TASKS)-1]*2)
        del before['code']
        with self.assertRaises(ValueError):
            e.compare([before], [after])

    def test_missing_or_invalid_metrics_fail_closed(self):
        for bad in (float('nan'), -1, True, None, '100'):
            sample = {task: dict(ok=True, ms=bad, calls=1) for task in e.TASKS}
            with self.assertRaises(ValueError):
                e.compare([sample], [sample])

    def test_capture_scoring_uses_actual_files_and_prompts(self):
        data = {}
        for task, (_, prompt) in e.TASKS.items():
            (self.root/'0'/task).mkdir(parents=True)
            data[task] = dict(prompt=prompt, state='done', reply='מוכן', calls=1, ms=10, ok=True)
        data['repair']['reply'] = 'result.json'
        (self.root/'0'/'repair'/'result.json').write_text('{"total":25}')
        manifest = self.root/'observations.json'
        manifest.write_text(json.dumps([data]))
        samples = e.read_captures(self.root)
        self.assertTrue(samples[0]['repair']['ok'])
        self.assertFalse(samples[0]['aggregate']['ok'])
        data['repair']['prompt'] = 'different'
        manifest.write_text(json.dumps([data]))
        with self.assertRaises(ValueError):
            e.read_captures(self.root)
