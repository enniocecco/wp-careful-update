import subprocess
import unittest

from careful_update.wordpress import error_line


class ErrorLineTest(unittest.TestCase):
    def line(self, stderr, stdout=b"Downloading...\n"):
        return error_line(subprocess.CompletedProcess([], 1, stdout=stdout, stderr=stderr))

    def test_finds_the_reason_of_a_php_error(self):
        self.assertEqual(
            self.line(
                b"Error: There has been a critical error on this website.\n\n"
                b"Uncaught Error: Call to undefined function x() in /demo.php:4\nStack trace:\n#0 {main}\n"
            ),
            "Uncaught Error: Call to undefined function x() in /demo.php:4",
        )

    def test_keeps_the_warning_that_explains_the_error(self):
        self.assertEqual(
            self.line(b"Warning: Download failed. Not Found\nError: No plugins updated (1 failed).\n"),
            "Warning: Download failed. Not Found / Error: No plugins updated (1 failed).",
        )

    def test_never_returns_nothing(self):
        self.assertEqual(self.line(b""), "Downloading...")
        self.assertEqual(self.line(b"", stdout=None), "no output, exit code 1")
