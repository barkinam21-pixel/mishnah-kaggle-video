"""User-supplied input/output cases run independently of the model verdict."""
import hashlib
import json
import re
import time


def validate(cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 3:
        raise ValueError("Provide one to three acceptance cases")
    keys = {"input", "note", "expected_input", "expected_note"}
    for case in cases:
        if not isinstance(case, dict) or set(case) != keys:
            raise ValueError("Invalid acceptance case fields")
        if any(type(value) is not str or len(value.encode()) > 1000 for value in case.values()):
            raise ValueError("Acceptance case value bound")
    if len(json.dumps(cases, ensure_ascii=False).encode()) > 6000:
        raise ValueError("Acceptance cases too large")
    return cases


def receipt(cases):
    raw = json.dumps(validate(cases), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"kind": "user_cases_v1", "cases_sha256": hashlib.sha256(raw).hexdigest(),
            "count": len(cases)}


def execution_hint(exc):
    # Never forward hidden-case exception messages or tracebacks to the planner.
    # These are fixed advisory strings, not proof of a particular failure cause.
    diagnostic = str(exc)
    if re.search(r"(?m)^_?csv\.Error:", diagnostic):
        return "CSV execution error; use csv.reader on a file or io.StringIO, not a list containing the whole text. Handle multiple rows and quoted fields."
    for kind, hint in (
        ("NameError", "Check all imports and variable definitions."),
        ("SyntaxError", "Check Python syntax and escaped newlines."),
        ("ZeroDivisionError", "Handle empty collections before dividing."),
        ("IndexError", "Handle empty collections and bounds."),
        ("ValueError", "Handle invalid or empty values according to the goal."),
        ("TypeError", "Check value types and empty-result handling."),
        ("FileNotFoundError", "Check required workspace paths."),
    ):
        if re.search(r"(?m)^" + kind + r":", diagnostic):
            return hint
    return "Execution failed on fresh input; review the program and its imported modules."


def mismatch_hint(actual, expected):
    if actual + "\n" == expected:
        return "missing terminal LF"
    if actual == expected + "\n":
        return "extra terminal LF"
    if actual.rstrip("\r\n") == expected.rstrip("\r\n"):
        return "terminal line-ending mismatch"
    if not actual or not expected:
        return "empty/nonempty output mismatch"
    if actual != expected and actual.endswith(expected):
        return "unexpected leading text; write only the required output"
    actual_lines, expected_lines = actual.splitlines(), expected.splitlines()
    if len(actual_lines) < len(expected_lines):
        if actual_lines == list(dict.fromkeys(expected_lines)):
            return "duplicate lines were removed; keep and count each required occurrence"
        return "too few output lines"
    if len(actual_lines) > len(expected_lines):
        return "too many output lines"
    return "content mismatch"


def check(cases, outputs, executor, deadline=None):
    """Run only published Python sources on fresh input; never run model-supplied tests."""
    validate(cases)
    if "main.py" not in outputs:
        raise ValueError("Independent acceptance requires main.py")
    sources = {name: content for name, content in outputs.items() if name.endswith(".py")}
    for index, case in enumerate(cases, 1):
        remaining = 20 if deadline is None else deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("Worker budget exhausted before acceptance")
        prefix = f"Independent acceptance case {index} failed"
        try:
            actual = executor({**sources, "input.txt": case["input"], "note.txt": case["note"]},
                              ["main.py"], ["input.txt", "note.txt"], remaining)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(prefix + ": " + execution_hint(exc)) from None
        expected = {"input.txt": case["expected_input"], "note.txt": case["expected_note"]}
        if actual != expected:
            if not isinstance(actual, dict) or set(actual) != set(expected) or any(type(v) is not str for v in actual.values()):
                raise ValueError(prefix + ": unexpected output contract")
            hints = [name + ": " + mismatch_hint(actual[name], value)
                     for name, value in expected.items() if actual[name] != value]
            raise ValueError(prefix + ": " + "; ".join(hints))
    return receipt(cases)
