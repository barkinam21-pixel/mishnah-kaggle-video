import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import subprocess
from client_timeout_diagnostics import run_once, summarize


class DiagnosticsTests(unittest.TestCase):
    def test_partial_bytes_are_counted(self):
        report = summarize(b'{"type":"step_start"}\n{"type":"text"}\n{"type":',
                           b'timestamp=x level=INFO message=stream providerID=opencode\n', timed_out=True)
        self.assertEqual(report['events']['text'], 1)
        self.assertTrue(report['stream_entered'])
        self.assertEqual(report['provider_receipt'], 'unverified')

    def test_no_raw_credentials_or_prompt(self):
        report = summarize('{"type":"error","secret":"private-token"}',
                           'message="stream error" secret=private-token prompt=private-task', timed_out=True)
        self.assertTrue(report['stream_error_logged'])
        self.assertNotIn('private-', json.dumps(report))

    def test_malformed_events_ignored(self):
        report = summarize('[1]\n{"type":[]}\nnot-json\n{"type":"unknown"}', '', timed_out=True)
        self.assertEqual(sum(report['events'].values()), 0)

    def test_runtime_marker_not_proof_of_delivery(self):
        report = summarize('', 'timestamp=x message="llm runtime selected"', timed_out=True)
        self.assertTrue(report['runtime_selected'])
        self.assertFalse(report['stream_entered'])
        self.assertEqual(report['provider_receipt'], 'unverified')

    def test_timeout_never_retries(self):
        with patch('client_timeout_diagnostics.subprocess.run', side_effect=subprocess.TimeoutExpired('fixture', 1, output=b'{"type":"text"}\n')) as call:
            result, report = run_once(['fixture'], env={}, cwd='.', timeout=1)
        self.assertIsNone(result)
        self.assertTrue(report['timed_out'])
        self.assertEqual(report['events']['text'], 1)
        self.assertEqual(call.call_count, 1)

    def test_actual_local_timeout_preserves_partial_output(self):
        with tempfile.TemporaryDirectory() as d:
            code = 'import sys,time; print(\'{"type":"step_start"}\',flush=True); print("message=stream",file=sys.stderr,flush=True); time.sleep(5)'
            result, report = run_once([sys.executable, '-I', '-c', code], env={'PATH':os.defpath}, cwd=d, timeout=1)
        self.assertIsNone(result)
        self.assertTrue(report['timed_out'])
        self.assertEqual(report['events']['step_start'], 1)
        self.assertTrue(report['stream_entered'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
