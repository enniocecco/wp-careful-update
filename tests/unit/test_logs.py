import tempfile
import unittest
from pathlib import Path

from careful_update import Stop, logs

OLD = "[18-Dec-2026 10:00:00 UTC] PHP Fatal error:  Allowed memory size of 100 bytes exhausted in /a.php:1\n"
SAME = "[18-Dec-2026 11:00:00 UTC] PHP Fatal error:  Allowed memory size of 999 bytes exhausted in /a.php:1\n"
NEW = "[Fri Dec 18 11:00:01 2026] [php:error] [pid 7] PHP Parse error:  syntax error in /b.php:2, referer: /x\n"
WARNING = "[18-Dec-2026 11:00:02 UTC] PHP Warning:  Undefined variable $c in /c.php:3\n"


class LogsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.log = Path(temporary.name) / "php.log"
        self.log.write_text(OLD)

    def append(self, text):
        with open(self.log, "a") as log:
            log.write(text)

    def test_reports_only_fatal_errors_never_seen_before(self):
        marks = logs.mark([self.log])
        self.append(SAME + NEW + NEW + WARNING)
        self.assertEqual(logs.new_fatals(marks), ["Parse error: syntax error in /b.php:2"])

    def test_survives_log_rotation(self):
        marks = logs.mark([self.log])
        self.log.write_text("PHP Parse error:  syntax error in /d.php:4\n")  # a new file, shorter than the old one
        self.assertEqual(logs.new_fatals(marks), ["Parse error: syntax error in /d.php:4"])

    def test_a_log_that_cannot_be_read_stops_the_run(self):
        with self.assertRaises(Stop):
            logs.mark([self.log.with_name("missing.log")])
