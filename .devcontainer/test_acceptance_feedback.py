import unittest
import acceptance

CASES = [{"input": "HIDDEN_INPUT", "note": "HIDDEN_NOTE",
          "expected_input": "HIDDEN_EXPECTED", "expected_note": "HIDDEN_RESULT\n"}]


class FeedbackTests(unittest.TestCase):
    def failure(self, execute):
        with self.assertRaisesRegex(ValueError, "Independent acceptance case 1 failed") as caught:
            acceptance.check(CASES, {"main.py": "fixture"}, execute)
        diagnostic = str(caught.exception)
        self.assertNotIn("HIDDEN_", diagnostic)
        return diagnostic

    def test_exact_success_and_unchanged_receipt(self):
        result = acceptance.check(CASES, {"main.py": "fixture"}, lambda *_: {
            "input.txt": "HIDDEN_EXPECTED", "note.txt": "HIDDEN_RESULT\n"})
        self.assertEqual(result, acceptance.receipt(CASES))

    def test_mismatch_classifications_without_values(self):
        diagnostic = self.failure(lambda *_: {"input.txt": "", "note.txt": "HIDDEN_RESULT"})
        self.assertIn("input.txt: empty/nonempty output mismatch", diagnostic)
        self.assertIn("note.txt: missing terminal LF", diagnostic)
        self.assertIn("extra terminal LF", self.failure(lambda *_: {
            "input.txt": "HIDDEN_EXPECTED\n", "note.txt": "HIDDEN_RESULT\n"}))
        self.assertIn("content mismatch", self.failure(lambda *_: {
            "input.txt": "HIDDEN_INPUT", "note.txt": "HIDDEN_RESULT\n"}))

    def test_csv_exception_hint_does_not_reveal_traceback(self):
        def execute(*_):
            raise ValueError('main.py: Traceback\n_csv.Error: HIDDEN_INPUT')
        diagnostic = self.failure(execute)
        self.assertIn("io.StringIO", diagnostic)
        self.assertNotIn("Traceback", diagnostic)

    def test_unknown_exception_message_is_not_forwarded(self):
        def execute(*_):
            raise ValueError("HIDDEN_INPUT")
        self.assertIn("Execution failed", self.failure(execute))

    def test_missing_output_is_rejected(self):
        self.assertIn("unexpected output contract", self.failure(lambda *_: {"input.txt": "HIDDEN_EXPECTED"}))

    def test_infrastructure_failure_is_not_converted_to_repair(self):
        def execute(*_):
            raise RuntimeError("worker unavailable")
        with self.assertRaisesRegex(RuntimeError, "worker unavailable"):
            acceptance.check(CASES, {"main.py": "fixture"}, execute)


if __name__ == "__main__":
    unittest.main()
