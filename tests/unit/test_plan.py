import tempfile
import unittest
from pathlib import Path

from careful_update import Stop, config, plan


def load(text):
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "site.ini"
        file.write_text(text)
        return config.load(file)


MINIMAL = "[site]\npath = /srv/www\nbackup_dir = /srv/backups\n"


class PlanTest(unittest.TestCase):
    settings = load(MINIMAL + "skip = fragile\nhold_major = shop\n")

    def reason(self, **changes):
        plugin = {
            "slug": "demo", "version": "9.9", "new_version": "10.0", "needs": "",
            "package": "https://downloads.wordpress.org/plugin/demo.10.0.zip", **changes,
        }
        return plan.reason_to_skip(plugin, self.settings)

    def test_updates_a_plugin_from_wordpress_org(self):
        self.assertEqual(self.reason(), "")

    def test_reasons_to_leave_a_plugin_alone(self):
        self.assertIn("skip list", self.reason(slug="fragile"))
        self.assertIn("no package offered", self.reason(package=""))
        self.assertIn("vendor.example", self.reason(package="https://vendor.example/downloads.wordpress.org.zip"))
        self.assertIn("needs PHP 9.0", self.reason(needs="PHP 9.0"))

    def test_holds_only_major_jumps(self):
        self.assertIn("major", self.reason(slug="shop"))
        self.assertEqual(self.reason(slug="shop", version="10.0", new_version="10.1"), "")


class ConfigTest(unittest.TestCase):
    def test_the_example_shows_every_setting_with_its_real_default(self):
        example = Path(__file__).parents[2] / "example.ini"
        loaded = config.load(example)
        defaults = load(f"[site]\npath = {loaded.path}\nbackup_dir = {loaded.backup_dir}\n")
        self.assertEqual(loaded, defaults)
        for name in config.DEFAULTS:
            self.assertIn(f"\n{name} =", example.read_text())

    def test_a_misspelled_setting_is_refused(self):
        with self.assertRaisesRegex(Stop, "skpi"):
            load(MINIMAL + "skpi = fragile\n")

    def test_backups_under_the_web_root_are_refused(self):
        with self.assertRaisesRegex(Stop, "web server could publish it"):
            load("[site]\npath = /srv/www\nbackup_dir = /srv/www/wp-content/backups\n")
