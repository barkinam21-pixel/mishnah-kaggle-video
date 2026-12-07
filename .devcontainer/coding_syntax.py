"""Compile bounded Python sources without executing them, inside the sandbox."""
import json


def syntax_diagnostic(files):
    """Return bounded source-local feedback, or None; never execute source."""
    for name, source in sorted(files.items()):
        if not name.endswith('.py'):
            continue
        try:
            compile(source.encode('utf-8'), name, 'exec', dont_inherit=True)
        except SyntaxError as exc:
            column = max(1, exc.offset or 1)
            start = max(0, column - 41)
            line = (exc.text or '').rstrip('\r\n')
            excerpt = json.dumps(line[start:start + 100], ensure_ascii=True)
            detail = json.dumps(exc.msg[:120], ensure_ascii=True)
            return (f'SyntaxError: {name}:{exc.lineno or 1}:{column}: {detail}; '
                    f'source@{start + 1}={excerpt}')[:480]
        except (ValueError, OverflowError, RecursionError) as exc:
            return f'CompileError: {name}: {type(exc).__name__}; simplify source'
    return None
