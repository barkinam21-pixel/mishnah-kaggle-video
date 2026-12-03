"""User-supplied input/output cases run independently of the model verdict."""
import hashlib
import json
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
        actual = executor({**sources, "input.txt": case["input"], "note.txt": case["note"]},
                          ["main.py"], ["input.txt", "note.txt"], remaining)
        if actual != {"input.txt": case["expected_input"], "note.txt": case["expected_note"]}:
            raise ValueError(f"Independent acceptance case {index} failed")
    return receipt(cases)
