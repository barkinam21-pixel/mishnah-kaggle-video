import csv
import io
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
import free_compare as f

META = b'schema = 2\n[cost.text.input]\nprice=0\ncache={read=0}\n[cost.text.output]\nprice=0\n'
MODEL = next(iter(f.PINS))
CANDIDATE = {'main.py': 'pass'}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.status = 200
        self.reply = {'model': MODEL, 'cost': 0, 'finish': 'stop', 'candidate': CANDIDATE}
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                owner.requests.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                raw = json.dumps(owner.reply).encode()
                self.send_response(owner.status)
                if owner.status == 302:
                    self.send_header("Location", "https://example.invalid/paid")
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.gate = f.MockGate(self.server.server_port)
        self.pins = patch.dict(f.PINS, {m: f.blob(META) for m in f.PINS})
        self.pins.start()
        self.addCleanup(self.pins.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 2) # shutdown runs first
        self.addCleanup(self.server.shutdown)

    def send(self, model=MODEL, task='csv', attempt=1, meta=META, catalog=None, feedback=None):
        return self.gate.request(model, task, attempt, meta, {model: 0} if catalog is None else catalog, feedback)

    def test_all_four_models_exact_routes_no_auth_hidden_cases_or_fallback(self):
        for model in f.PINS:
            self.reply['model'] = model
            self.assertEqual(self.send(model), CANDIDATE)
        self.assertEqual(len(self.requests), 4)
        for path, headers, body in self.requests:
            self.assertEqual(path, '/mock-inference')
            self.assertNotIn('Authorization', headers)
            self.assertEqual(body['max_cost'], 0)
            self.assertEqual(body['max_tokens'], 1024)
            self.assertNotIn('sum_squares=155', json.dumps(body))

    def test_price_drift_and_unknown_model_no_requests(self):
        for kwargs in ({'meta': META + b'# changed'}, {'model': 'opencode/paid'}, {'catalog': {}}, {'catalog': {MODEL: 1}}, {'catalog': {MODEL: False}}):
            with self.assertRaises(ValueError): self.send(**kwargs)
        self.assertEqual(self.requests, [])

    def test_pinned_nonzero_price_and_bool_price_rejected(self):
        for raw in (META.replace(b'price=0', b'price=1'), META.replace(b'price=0', b'price=false')):
            with patch.dict(f.PINS, {MODEL: f.blob(raw)}):
                with self.assertRaises(ValueError): self.send(meta=raw)
        self.assertEqual(self.requests, [])

    def test_retry_and_replay_are_bounded(self):
        with self.assertRaises(RuntimeError): self.send(attempt=2, feedback='syntax')
        self.send()
        with self.assertRaises(RuntimeError): self.send()
        self.send(attempt=2, feedback='syntax')
        with self.assertRaises(RuntimeError): self.send(attempt=2, feedback='syntax')
        self.assertEqual(len(self.requests), 2)

    def test_wrong_model_stops_all_requests(self):
        self.reply['model'] = 'opencode/paid'
        with self.assertRaises(ValueError): self.send()
        with self.assertRaises(RuntimeError): self.send(task='json')
        self.assertEqual(len(self.requests), 1)

    def test_nonzero_cost_stops_all_requests(self):
        self.reply['cost'] = 0.01
        with self.assertRaises(ValueError): self.send()
        with self.assertRaises(RuntimeError): self.send(task='json')
        self.assertEqual(len(self.requests), 1)

    def test_transport_failure_consumes_attempt_and_stops(self):
        with patch('free_compare.http.client.HTTPConnection.request', side_effect=TimeoutError):
            with self.assertRaises(TimeoutError): self.send()
        self.assertIn((MODEL, 'csv', 1), self.gate.used)
        with self.assertRaises(RuntimeError): self.send(task='json')
        self.assertEqual(self.requests, [])

    def test_redirect_is_not_followed(self):
        self.status = 302
        with self.assertRaises(ValueError): self.send()
        self.assertTrue(self.gate.stopped)
        self.assertEqual(len(self.requests), 1)

    def test_full_session_has_exactly_sixteen_attempts(self):
        for model in f.PINS:
            self.reply["model"] = model
            for task in f.PROMPTS:
                self.send(model, task)
                self.send(model, task, 2, feedback="mismatch")
        self.assertEqual(len(self.requests), 16)
        with self.assertRaises(RuntimeError): self.send()

    def test_untrusted_candidate_stops(self):
        self.reply['candidate'] = {'main.py': 'pass', '../x.py': 'bad'}
        with self.assertRaises(ValueError): self.send()
        self.assertTrue(self.gate.stopped)


class GradingTests(unittest.TestCase):
    def test_exact_independent_scores_and_fresh_inputs(self):
        seen = []
        def executor(files, steps, outputs, timeout):
            seen.append(files['input.txt'])
            index = len(seen) - 1
            _, expected, note = f.CASES['csv'][index]
            return {'input.txt': expected, 'note.txt': note if index != 1 else note + '\n'}
        report = f.grade('csv', CANDIDATE, executor)
        self.assertEqual(report, {'passed': 2, 'total': 3, 'results': ['pass', 'mismatch', 'pass']})
        self.assertEqual(seen, [v[0] for v in f.CASES['csv']])

    def test_syntax_failure_and_infrastructure_failure_distinguished(self):
        def syntax(*_): raise ValueError('SyntaxError: main.py:1:1: secret')
        self.assertEqual(f.grade('json', CANDIDATE, syntax)['results'], ['syntax'] * 3)
        def infrastructure(*_): raise RuntimeError('backend down')
        with self.assertRaises(RuntimeError): f.grade('json', CANDIDATE, infrastructure)

    def test_fixture_answers_against_independent_reference(self):
        for raw, output, note in f.CASES["csv"]:
            values = set()
            for row in csv.reader(io.StringIO(raw)):
                for cell in row:
                    try: values.add(int(cell))
                    except ValueError: pass
            self.assertEqual(output, ",".join(map(str, sorted(values))))
            self.assertEqual(note, f"count={len(values)};sum_squares={sum(n*n for n in values)}")
        for raw, output, note in f.CASES["json"]:
            groups = {}
            for row in json.loads(raw):
                if isinstance(row, dict) and isinstance(row.get("group"), str) and type(row.get("amount")) is int:
                    group = row["group"]
                    groups[group] = groups.get(group, 0) + row["amount"]
            self.assertEqual(output, json.dumps(groups, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            self.assertEqual(note, f"groups={len(groups)};total={sum(groups.values())}")

    def test_ambiguous_json_refused(self):
        for raw in ('{"cost":1,"cost":0}', '{"cost":NaN}'):
            with self.assertRaises(ValueError): f.strict_json(raw)

    def test_bad_candidate_refused_before_executor(self):
        with self.assertRaises(ValueError): f.grade('csv', {'other.py': 'pass'}, lambda *_: self.fail('executed'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
