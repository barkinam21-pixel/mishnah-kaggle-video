"""Offline source-integrity gate for immutable Hermes candidates."""
import ast
import pathlib
import sys
import unittest
from collections import defaultdict

CORE = ('requested', 'execute_request', 'dispatch', 'Handler')
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def check_source(filename, data):
    compile(data, filename, 'exec')
    tree = ast.parse(data, filename=filename)
    definitions = defaultdict(list)
    for node in tree.body:
        if isinstance(node, DEFINITIONS):
            definitions[node.name].append(node.lineno)
    for name, lines in definitions.items():
        if len(lines) > 1:
            raise ValueError(f'{filename}: duplicate top-level definition {name} at lines {lines}')
    if pathlib.Path(filename).name == 'pilot_chat.py':
        missing = [name for name in CORE if name not in definitions]
        if missing:
            raise ValueError(f'{filename}: missing core definitions: {", ".join(missing)}')

        # A duplicated HTTP handler silently replaces the earlier implementation.
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == 'Handler':
                methods = defaultdict(list)
                for member in node.body:
                    if isinstance(member, DEFINITIONS):
                        methods[member.name].append(member.lineno)
                for name, lines in methods.items():
                    if len(lines) > 1:
                        raise ValueError(f'{filename}: duplicate Handler definition {name} at lines {lines}')


class GuardTests(unittest.TestCase):
    VALID = b'def requested(): pass\ndef execute_request(): pass\ndef dispatch(): pass\nclass Handler: pass\n'

    def test_valid_chat(self):
        check_source('pilot_chat.py', self.VALID)

    def test_invalid_syntax(self):
        with self.assertRaises(SyntaxError):
            check_source('pilot_chat.py', self.VALID + b'x = (\n')

    def test_duplicate_core(self):
        with self.assertRaisesRegex(ValueError, 'duplicate top-level definition requested'):
            check_source('pilot_chat.py', self.VALID + b'def requested(): pass\n')

    def test_duplicate_non_core(self):
        with self.assertRaisesRegex(ValueError, 'duplicate top-level definition helper'):
            check_source('pilot_chat.py', self.VALID + b'def helper(): pass\nasync def helper(): pass\n')

    def test_duplicate_companion(self):
        with self.assertRaisesRegex(ValueError, 'duplicate top-level definition Helper'):
            check_source('pilot_media.py', b'class Helper: pass\ndef Helper(): pass\n')

    def test_missing_core(self):
        with self.assertRaisesRegex(ValueError, 'missing core definitions: Handler'):
            check_source('pilot_chat.py', self.VALID.replace(b'class Handler: pass\n', b''))

    def test_nested_names_are_independent(self):
        check_source('pilot_game.py', b'def a():\n    def helper(): pass\ndef b():\n    def helper(): pass\n')

    def test_duplicate_handler_method(self):
        data = self.VALID.replace(b'class Handler: pass', b'class Handler:\n    def do_POST(self): pass\n    def do_POST(self): pass')
        with self.assertRaisesRegex(ValueError, 'duplicate Handler definition do_POST'):
            check_source('pilot_chat.py', data)

    def test_duplicate_handler_method_mixed_async(self):
        data = self.VALID.replace(b'class Handler: pass', b'class Handler:\n    def valid_csrf(self): pass\n    async def valid_csrf(self): pass')
        with self.assertRaisesRegex(ValueError, 'duplicate Handler definition valid_csrf'):
            check_source('pilot_chat.py', data)

    def test_handler_names_independent_of_other_classes(self):
        data = self.VALID.replace(b'class Handler: pass', b'class Handler:\n    def do_GET(self): pass\nclass Other:\n    def do_GET(self): pass')
        check_source('pilot_chat.py', data)

    def test_no_source_execution(self):
        check_source('pilot_chat.py', self.VALID + b'raise RuntimeError("must not execute")\n')


def main(args):
    if args == ['--self-test']:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GuardTests)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    if not args:
        print('usage: pilot_source_guard.py SOURCE... | --self-test', file=sys.stderr)
        return 2
    for filename in args:
        try:
            check_source(filename, pathlib.Path(filename).read_bytes())
        except (OSError, SyntaxError, ValueError) as exc:
            print(f'Source integrity failed: {exc}', file=sys.stderr)
            return 1
    print(f'Source integrity passed: {len(args)} files')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
