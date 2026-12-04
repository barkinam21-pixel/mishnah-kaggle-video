import unittest

from acceptance import mismatch_hint


class RepairFeedbackTest(unittest.TestCase):
    def test_removed_duplicates_are_reported_without_revealing_values(self):
        actual = "sensitive-one\nsensitive-two\n"
        expected = "sensitive-one\nsensitive-two\nsensitive-one\n"
        self.assertEqual(
            mismatch_hint(actual, expected),
            "duplicate lines were removed; keep and count each required occurrence",
        )

    def test_other_missing_lines_do_not_report_deduplication(self):
        self.assertEqual(mismatch_hint("oak\n", "oak\npine\n"), "too few output lines")


if __name__ == "__main__":
    unittest.main()
