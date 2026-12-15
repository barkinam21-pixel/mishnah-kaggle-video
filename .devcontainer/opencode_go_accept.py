"""Opt-in synthetic coding acceptance, separate from offline Hermes/Qwen.

Run only in an existing authorized Codespace with Go Extra Usage disabled.
No installation, existing queue access, fallback, or user project data.
"""
import http.client
import json
import os
import pathlib
import tempfile
import uuid

HOST = 'opencode.ai'
MODEL = 'deepseek-v4.1-flash'
USAGE = '/inference/go/v1/usage'
CHAT = '/inference/go/openai/v1/chat/completions'
MAX_BYTES = 128 * 1024


def validate_usage(payload):
    meters = payload.get('usage', {})
    for name in ('rolling', 'weekly', 'monthly'):
        meter = meters.get(name, {})
        percent = meter.get('percent')
        if meter.get('status') != 'ok' or type(percent) is not int or not 0 <= percent < 90:
            raise RuntimeError('Go allowance unavailable or above pilot threshold: ' + name)


def response_text(payload, cap):
    if payload.get('model') != MODEL:
        raise RuntimeError('Unexpected Go response model')
    choices = payload.get('choices')
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError('Unexpected Go choices')
    choice = choices[0]
    message = choice.get('message', {})
    usage = payload.get('usage', {})
    tokens = usage.get('completion_tokens')
    if choice.get('finish_reason') != 'stop' or message.get('tool_calls') or message.get('function_call'):
        raise RuntimeError('Incomplete generation or tool request')
    if type(tokens) is not int or not 0 < tokens <= cap:
        raise RuntimeError('Missing or excessive completion token count')
    text = message.get('content')
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 6000:
        raise ValueError('Response bound')
    return text.strip()


class GoPlanner:
    def __init__(self, key):
        if not isinstance(key, str) or not key or any(c.isspace() for c in key):
            raise ValueError('Go key required from secure environment')
        self.key = key
        self.session = 'ses_' + uuid.uuid4().hex
        self.calls = 0

    def request(self, method, route, body=None):
        if (method, route) not in (('GET', USAGE), ('POST', CHAT)):
            raise RuntimeError('Unexpected request route')
        conn = http.client.HTTPSConnection(HOST, timeout=45)
        try:
            conn.request(method, route, body, {'Authorization': 'Bearer ' + self.key,
                         'Content-Type': 'application/json', 'User-Agent': 'agent-cloud-pilot-go/1.0',
                         'x-opencode-session': self.session})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError('Go HTTP status ' + str(response.status))
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError('Response size bound')
            return json.loads(raw)
        finally:
            conn.close()

    def ask(self, phase, data):
        import coding_tasks, live_flexible, local_planner
        if self.calls >= 5:
            raise RuntimeError('Go pilot call limit')
        if data.get('kind') not in ('coding', 'workflow', 'files'):
            raise ValueError('Unsupported pilot task')
        prompt = live_flexible.build_prompt(phase, data)
        cap = coding_tasks.CODING_TOKENS if coding_tasks.coding_generation(phase, data) else coding_tasks.STANDARD_TOKENS
        body = json.dumps({'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}],
                           'stream': False, 'max_tokens': cap}).encode()
        if len(body) > MAX_BYTES:
            raise ValueError('Request size bound')
        validate_usage(self.request('GET', USAGE))
        self.calls += 1
        text = response_text(self.request('POST', CHAT, body), cap)
        return local_planner.plan_text(phase, data, text)


def accept():
    import autonomous, coding_tasks, hermes_mobile_runtime, live_flexible, local_cpu, mobile_queue
    if os.environ.get('PILOT_GO_EXTRA_USAGE_OFF_CONFIRMED') != '1':
        raise RuntimeError('Confirm Extra Usage off in Console before running')
    local_cpu.gates()
    hermes_mobile_runtime.require_private_port()
    archive = pathlib.Path(os.environ.get(coding_tasks.WASI_ROOT, ''))
    if not archive.is_absolute() or not archive.is_dir():
        raise RuntimeError('Explicit existing pinned WASI archive directory required')
    coding_tasks.preflight_wasi()
    key = os.environ.pop('OPENCODE_GO_API_KEY', '')
    planner = GoPlanner(key)
    validate_usage(planner.request('GET', USAGE))
    # Only this fixed fixture is submitted. No existing queue or memory is opened.
    cases = [{'input': 'name,score\na,2\nb,11\nc,-3\n', 'note': 'keep',
              'expected_input': 'name,score\nb,11\na,2\nc,-3\n', 'expected_note': 'keep'},
             {'input': 'name,score\nx,5\ny,5\nz,0\n', 'note': '?',
              'expected_input': 'name,score\nx,5\ny,5\nz,0\n', 'expected_note': '?'}]
    with tempfile.TemporaryDirectory(prefix='go-coding-accept-') as directory:
        root = pathlib.Path(directory)
        db = live_flexible.open_queue(root)
        try:
            job = autonomous.submit(db, 'In exactly one step create reusable main.py that reads fresh CSV input.txt, sorts rows descending by integer score with stable ties, preserves the header and note.txt, writes input.txt in place with LF line endings and exports main.py, input.txt and note.txt.',
                {'input.txt': 'name,score\np,1\nq,10\n', 'note.txt': 'unchanged'}, '',
                synthetic_confirmed=True, cases=cases)
        finally:
            db.close()
        mobile_queue.run_worker(root, lambda: planner, 1, 360, coding_executor=coding_tasks.execute, stop_when_idle=True)
        db = live_flexible.open_queue(root)
        try:
            result = autonomous.status(db, job)
            if result['phase'] != 'complete':
                raise RuntimeError('Go workflow incomplete')
            outputs = autonomous.completed_outputs(db, root, job)
            if outputs.get('input.txt') != 'name,score\nq,10\np,1\n' or outputs.get('note.txt') != 'unchanged':
                raise RuntimeError('Independent initial-output check failed')
            if result['steps'][-1]['receipt']['verification'] != 'user_cases_v1':
                raise RuntimeError('Independent acceptance receipt missing')
            print(json.dumps({'pass': True, 'model': MODEL, 'posts': planner.calls, 'independent_cases': len(cases)}))
        finally:
            db.close()


if __name__ == '__main__':
    accept()
