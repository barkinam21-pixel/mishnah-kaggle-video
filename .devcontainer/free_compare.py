"""Offline benchmark and loopback-only budget protocol; NO live inference route."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import tomllib
from threading import Lock

PINS = {
    'opencode/deepseek-v4.1-flash-free': '52b5ae61d0617d1125e30e7ea16328800667fe96',
    'opencode/flint-40b-free': '426dd157df56050a8f70c90838900237318fc7c8',
    'opencode/mimo-v2.6-flash-free': '914e09d811e04db991408607ca6914e6afaf1e36',
    'opencode/nemotron-3.5-lightning-free': 'f2848145930465edac0f79a54055673adbc67ca1',
}
ZERO = {'text': {'input': {'price': 0, 'cache': {'read': 0}}, 'output': {'price': 0}}}
MAX_BODY = 65536
PROMPTS = {
    'csv': 'Write reusable main.py (optional parser.py). Read signed integers from multiline CSV input.txt, ignore invalid fields, deduplicate and sort. Replace input.txt with comma-separated integers, no final newline. Replace note.txt with count=N;sum_squares=S, no final newline. Return only a JSON object mapping Python filenames to complete source. No tools, network or subprocesses.',
    'json': 'Write reusable main.py (optional parser.py). Read a JSON array from input.txt. Each valid row has string group and integer amount (not boolean). Ignore invalid rows; sum amounts per group. Replace input.txt with sorted-key compact JSON object (ensure_ascii=False), no final newline. Replace note.txt with groups=N;total=S, no final newline. Return only a JSON object mapping Python filenames to complete source. No tools, network or subprocesses.',
}
CASES = {
    'csv': [
        ('"11",+5,-3\n5,bad', '-3,5,11', 'count=3;sum_squares=155'),
        ('bad,\n?', '', 'count=0;sum_squares=0'),
        ('0,-2,+2\n-2, 7', '-2,0,2,7', 'count=4;sum_squares=57'),
    ],
    'json': [
        ('[{"group":"b","amount":3},{"group":"a","amount":-1},{"group":"b","amount":2}]', '{"a":-1,"b":5}', 'groups=2;total=4'),
        ('[{"group":"x","amount":true},null,{}]', '{}', 'groups=0;total=0'),
        ('[{"group":"é","amount":-4},{"group":"é","amount":4},{"group":"z","amount":0}]', '{"z":0,"é":0}', 'groups=2;total=0'),
    ],
}


def strict_json(raw):
    def unique(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError("duplicate JSON field")
            result[k] = v
        return result
    def invalid(value):
        raise ValueError("invalid JSON constant")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def zero(value):
    return type(value) in (int, float) and value == 0


def validate_metadata(model, raw):
    if model not in PINS or type(raw) is not bytes or len(raw) > MAX_BODY or blob(raw) != PINS[model]:
        raise ValueError('unapproved model or changed price metadata')
    data = tomllib.loads(raw.decode())
    if data.get('schema') != 2 or data.get('status') == 'deprecated' or data.get('cost') != ZERO:
        raise ValueError('zero price not established')
    cost = data['cost']['text']
    if not all(zero(v) for v in (cost['input']['price'], cost['input']['cache']['read'], cost['output']['price'])):
        raise ValueError('invalid price types')


class MockGate:
    """Test-only protocol, fixed literal loopback, never a remote provider client."""
    def __init__(self, port):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('invalid port')
        self.port = port
        self.used = set()
        self.stopped = False
        self.lock = Lock()

    def request(self, model, task, attempt, metadata, catalog, feedback=None):
        with self.lock:
            return self._request(model, task, attempt, metadata, catalog, feedback)

    def _request(self, model, task, attempt, metadata, catalog, feedback):
        if self.stopped:
            raise RuntimeError('gate stopped')
        validate_metadata(model, metadata)
        if type(catalog) is not dict or model not in catalog or not zero(catalog[model]):
            raise ValueError('mock catalog price unavailable or nonzero')
        if task not in PROMPTS or type(attempt) is not int or attempt not in (1, 2):
            raise ValueError('unknown fixture or attempt')
        if attempt == 1 and feedback is not None or attempt == 2 and feedback not in ('syntax', 'execution', 'mismatch'):
            raise ValueError('invalid fixed feedback')
        key = (model, task, attempt)
        if key in self.used or len(self.used) >= 16 or attempt == 2 and (model, task, 1) not in self.used:
            raise RuntimeError('request budget exhausted or out of order')
        self.used.add(key)  # Consume before network; never retry on timeout.
        body = json.dumps({'model': model, 'task': task, 'prompt': PROMPTS[task], 'attempt': attempt,
                           'feedback': feedback, 'max_tokens': 1024, 'max_cost': 0}).encode()
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            conn.request('POST', '/mock-inference', body, {'Content-Type': 'application/json'})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError('mock HTTP rejected; no redirects')
            raw = response.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise ValueError('oversized response')
            data = strict_json(raw)
            if type(data) is not dict or set(data) != {'model', 'cost', 'finish', 'candidate'} or data['model'] != model or not zero(data['cost']) or data['finish'] != 'stop':
                raise ValueError('wrong model, cost, finish or unexpected response')
            return parse_candidate(data['candidate'])
        except Exception:
            self.stopped = True
            raise
        finally:
            conn.close()


def parse_candidate(candidate):
    if type(candidate) is not dict or 'main.py' not in candidate or not set(candidate) <= {'main.py', 'parser.py'}:
        raise ValueError('candidate source contract')
    if any(type(v) is not str or len(v.encode()) > 6000 for v in candidate.values()):
        raise ValueError('candidate source bound')
    return dict(candidate)


def grade(task, candidate, executor):
    """Independent fixed cases. Executor must be the existing isolated WASI backend outside tests."""
    source = parse_candidate(candidate)
    results = []
    for value, expected_input, expected_note in CASES[task]:
        try:
            actual = executor({**source, 'input.txt': value, 'note.txt': 'fixture'},
                              ['main.py'], ['input.txt', 'note.txt'], 20)
        except ValueError as exc:
            results.append('syntax' if str(exc).startswith('SyntaxError:') else 'execution')
            continue
        results.append('pass' if actual == {'input.txt': expected_input, 'note.txt': expected_note} else 'mismatch')
    return {'passed': results.count('pass'), 'total': len(results), 'results': results}


def grade_wasi(task, candidate):
    import coding_tasks
    if not os.environ.get(coding_tasks.WASI_ROOT):
        raise RuntimeError('existing pinned WASI assets required; no fallback')
    return grade(task, candidate, coding_tasks.execute)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task', choices=PROMPTS)
    parser.add_argument('candidate', type=Path, help='saved synthetic response JSON, not a provider connection')
    args = parser.parse_args()
    with args.candidate.open('rb') as stream:
        raw = stream.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        raise ValueError('candidate file bound')
    result = grade_wasi(args.task, strict_json(raw))
    print(json.dumps({'task': args.task, 'candidate_sha256': hashlib.sha256(raw).hexdigest(), **result}))


if __name__ == '__main__':
    main()
