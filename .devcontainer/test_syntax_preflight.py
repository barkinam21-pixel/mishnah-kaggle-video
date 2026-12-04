"""New compile-only regressions; no model calls or sandbox installation."""
import unittest
from coding_syntax import syntax_diagnostic


class SyntaxPreflightTests(unittest.TestCase):
    def test_compile_never_executes_valid_source(self):
        source = 'raise AssertionError("must not execute")\n'
        self.assertIsNone(syntax_diagnostic({'parser.py': source}))

    def test_detect_literal_backslash_n_in_continuation(self):
        source = 'x = 1 + ' + chr(92) + 'n 2\n'
        result = syntax_diagnostic({'parser.py': source})
        self.assertIn('SyntaxError: parser.py:1:', result)
        self.assertIn('line continuation', result)
        self.assertIn('source@', result)

    def test_check_all_sources_including_unused_helper(self):
        result = syntax_diagnostic({'main.py': 'raise RuntimeError("never run")',
                                    'parser.py': 'def parse(:\n'})
        self.assertIn('SyntaxError: parser.py:1:', result)

    def test_valid_escaped_newlines_inside_string_preserved(self):
        self.assertIsNone(syntax_diagnostic({'main.py': 'value = "a\\nb"\n'}))

    def test_actual_line_continuation_accepted(self):
        self.assertIsNone(syntax_diagnostic({'main.py': 'x = 1 + ' + chr(92) + '\n 2\n'}))

    def test_indentation_error_reports_correct_line(self):
        result = syntax_diagnostic({'lib/parser.py': 'def parse():\nreturn 1\n'})
        self.assertIn('SyntaxError: lib/parser.py:2:', result)

    def test_bounded_single_line_feedback(self):
        result = syntax_diagnostic({'main.py': 'x = ' + ' ' * 500 + '!'})
        self.assertLessEqual(len(result), 480)
        self.assertNotIn('\n', result)
        self.assertIn('source@', result)

    def test_non_python_data_not_compiled(self):
        self.assertIsNone(syntax_diagnostic({'input.txt': 'not valid Python !!!!',
                                             'main.py': 'x = 1'}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
