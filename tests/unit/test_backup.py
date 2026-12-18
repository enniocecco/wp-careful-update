import gzip
import tempfile
import unittest
from pathlib import Path

from careful_update import Stop, backup

DUMP = b"""-- MariaDB dump
CREATE TABLE `wp_options` (
INSERT INTO `wp_options` VALUES ('CREATE TABLE `wp_users` (');
CREATE TABLE `wp_posts` (
/*!50001 CREATE VIEW `wp_report` AS SELECT 1 */;
-- Dump completed on 2026-12-18 10:00:00
"""


class BackupTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "backup"
        self.plugins = Path(temporary.name) / "plugins"
        (self.plugins / "demo/inc").mkdir(parents=True)
        self.folder.mkdir()
        (self.plugins / "demo/demo.php").write_text("version 1")
        (self.plugins / "demo/inc/more.php").write_text("more")
        (self.plugins / "hello.php").write_text("a plugin without a folder")


class DatabaseTest(BackupTest):
    def verify(self, content, tables=("wp_options", "wp_posts", "wp_report")):
        dump = self.folder / "dump.sql.gz"
        dump.write_bytes(content)
        backup.verify_database(dump, list(tables))

    def test_accepts_a_complete_dump(self):
        self.verify(gzip.compress(DUMP))

    def test_refuses_a_dump_without_its_last_line(self):
        with self.assertRaisesRegex(Stop, "cut short"):
            self.verify(gzip.compress(DUMP[: DUMP.index(b"-- Dump completed")]))

    def test_refuses_a_dump_without_a_table(self):
        # wp_users is only mentioned inside a row: that does not count.
        with self.assertRaisesRegex(Stop, "lacks these tables: wp_users"):
            self.verify(gzip.compress(DUMP), tables=("wp_options", "wp_users"))

    def test_refuses_a_damaged_file(self):
        whole = gzip.compress(DUMP)
        for damaged in (whole[: len(whole) // 2], whole[:-6] + b"\0\0" + whole[-4:], b""):
            with self.assertRaises(Stop):
                self.verify(damaged)


class PluginsTest(BackupTest):
    def setUp(self):
        super().setUp()
        self.archive = self.folder / backup.PLUGINS
        with backup.tarfile.open(self.archive, "w:gz") as tar:
            tar.add(self.plugins, arcname=".")

    def test_accepts_a_complete_archive(self):
        self.assertEqual(backup.verify_plugins(self.archive, self.plugins), 3)

    def test_refuses_an_archive_cut_short(self):
        self.archive.write_bytes(self.archive.read_bytes()[:-60])
        with self.assertRaises(Stop):
            backup.verify_plugins(self.archive, self.plugins)

    def test_refuses_an_archive_that_differs_from_the_folder(self):
        (self.plugins / "demo/inc/more.php").write_text("MORE")
        with self.assertRaisesRegex(Stop, "1 plugin files are missing or different"):
            backup.verify_plugins(self.archive, self.plugins)

    def test_restores_one_plugin_and_leaves_the_others_alone(self):
        (self.plugins / "demo/demo.php").write_text("version 2")
        (self.plugins / "demo/new-file.php").write_text("only in version 2")
        (self.plugins / "hello.php").write_text("changed later")
        backup.restore_plugin(self.folder, self.plugins, "demo/demo.php")
        self.assertEqual((self.plugins / "demo/demo.php").read_text(), "version 1")
        self.assertFalse((self.plugins / "demo/new-file.php").exists())
        self.assertEqual((self.plugins / "hello.php").read_text(), "changed later")
        self.assertEqual((self.folder / "broken-demo/demo.php").read_text(), "version 2")

    def test_restores_a_plugin_that_is_a_single_file_or_has_disappeared(self):
        (self.plugins / "hello.php").unlink()
        backup.restore_plugin(self.folder, self.plugins, "hello.php")
        self.assertEqual((self.plugins / "hello.php").read_text(), "a plugin without a folder")
