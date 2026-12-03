"""Bounded, redacted diagnostics for an official OpenCode CLI attempt."""
import json
import re
import subprocess

LIMIT = 65536
EVENT_TYPES = frozenset(('step_start', 'text', 'step_finish', 'error', 'tool_use', 'tool_call'))


def _tail(value):
    if isinstance(value, bytes):
        return value[-LIMIT:].decode('utf-8', errors='replace')
    return (value or '')[-LIMIT:]


def summarize(stdout, stderr, *, timed_out):
    """Report only fixed labels and counts, never raw prompts, errors or credentials."""
    counts = dict.fromkeys(sorted(EVENT_TYPES), 0)
    for line in _tail(stdout).splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get('type'), str) and event['type'] in counts:
            counts[event['type']] += 1
    logs = _tail(stderr)
    stream = any(re.search(r'(?:^| )message=stream(?: |$)', line) for line in logs.splitlines())
    runtime = any('message="llm runtime selected"' in line for line in logs.splitlines())
    stream_error = any('message="stream error"' in line for line in logs.splitlines())
    return {'timed_out': bool(timed_out), 'events': counts, 'stream_entered': stream,
            'runtime_selected': runtime, 'stream_error_logged': stream_error,
            'provider_receipt': 'unverified'}


def run_once(argv, *, env, cwd, timeout):
    """One subprocess call; timeout preserves a redacted summary, never retries.

    Caller must enforce all existing zero-cost and isolation gates before invocation.
    This helper is not a transport or a billing control.
    """
    try:
        result = subprocess.run(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        return None, summarize(exc.stdout, exc.stderr, timed_out=True)
    return result, summarize(result.stdout, result.stderr, timed_out=False)
