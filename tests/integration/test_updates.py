"""Runs the real tool against a real WordPress that offers broken updates.

Each "update" is the demo plugin, demo-form.php, with one thing changed: the test shows exactly
what is wrong with it. Run these with tests/integration/run.sh: they need the container.
"""

import json
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from careful_update.wordpress import WordPress

TOOL = "/tool/wp-careful-update"
WORDPRESS = Path("/var/www/html")
PLUGIN = WORDPRESS / "wp-content/plugins/demo-form"
OFFERS = WORDPRESS / "wp-content/test-updates"
PHP_LOG = Path("/var/log/php/error.log")
MAIL_LOG = Path("/tmp/mail.log")
BACKUPS = Path("/var/backups/site")
DEMO = (Path(__file__).parent / "demo-form.php").read_text()
FORM = DEMO[DEMO.index("<form"):DEMO.index("</form>") + len("</form>")]


def wp(*args):
    return subprocess.run(
        ["wp", f"--path={WORDPRESS}", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def setUpModule():
    wp("core", "install", "--url=http://localhost", "--title=Demo site", "--admin_user=admin",
       "--admin_email=admin@example.com", "--skip-email")
    wp("post", "create", "--post_type=page", "--post_status=publish", "--post_title=Contact",
       "--post_name=contact", "--post_content=[demo_form]")


class UpdateTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        """Start each test from a healthy site with version 1.0.0 of the demo plugin."""
        shutil.rmtree(PLUGIN, ignore_errors=True)
        shutil.rmtree(OFFERS, ignore_errors=True)
        PLUGIN.mkdir()
        OFFERS.mkdir()
        (PLUGIN / "demo-form.php").write_text(DEMO)
        for backup in BACKUPS.iterdir():
            shutil.rmtree(backup)
        PHP_LOG.write_text("")
        wp("option", "delete", "demo_form_title")
        wp("db", "query", "DROP TABLE IF EXISTS wp_demo_log")
        wp("plugin", "activate", "demo-form")
        time.sleep(3)  # let the web server notice the files, see settle_seconds

    def offer(self, code):
        """Make WordPress offer this code as version 1.1.0 of the demo plugin."""
        code = code.replace("Version: 1.0.0", "Version: 1.1.0")
        with zipfile.ZipFile(OFFERS / "demo-form.zip", "w") as package:
            package.writestr("demo-form/demo-form.php", code)
        url = "http://localhost/wp-content/test-updates/demo-form.zip"
        offer = {"slug": "demo-form", "plugin": "demo-form/demo-form.php", "new_version": "1.1.0", "package": url}
        (OFFERS / "offer.json").write_text(json.dumps(offer))

    def start(self, *options, **settings):
        settings = {
            "path": WORDPRESS, "backup_dir": BACKUPS, "php_logs": PHP_LOG, "package_hosts": "localhost", **settings
        }
        with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as config:
            config.write("[site]\n" + "".join(f"{name} = {value}\n" for name, value in settings.items()))
        self.addCleanup(Path(config.name).unlink)
        process = subprocess.Popen(
            [TOOL, config.name, *options], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)  # does nothing if it has already ended, as it should
        return process

    def run_tool(self, *options, **settings):
        process = self.start(*options, **settings)
        output = process.communicate()[0]
        print(f"\n{output}")
        return process.returncode, output

    def installed(self, version):
        try:
            return f"Version: {version}" in (PLUGIN / "demo-form.php").read_text()
        except FileNotFoundError:  # WordPress is replacing it right now
            return False

    def assert_version(self, version):
        self.assertTrue(self.installed(version), f"version {version} is not the installed one")

    def assert_rolled_back(self, expected_reason):
        """Run the tool for real and check that it saw the problem and put the old version back."""
        code, output = self.run_tool("--apply")
        self.assertRegex(output, f"BROKEN: .*{expected_reason}")
        self.assertIn("ROLLED BACK to 1.0.0, checked again: same as before the update", output)
        self.assertEqual(code, 1)
        self.assertEqual((PLUGIN / "demo-form.php").read_text(), DEMO)
        self.assertEqual(wp("plugin", "get", "demo-form", "--field=status"), "active")
        self.assertIn("<form", wp("eval", "echo wp_remote_retrieve_body(wp_remote_get(home_url('/contact/')));"))
        return output


class HealthyUpdates(UpdateTest):
    def test_dry_run_is_the_default_and_changes_nothing(self):
        self.offer(DEMO)
        code, output = self.run_tool()
        self.assertEqual(code, 0)
        self.assertIn("update  demo-form 1.0.0 -> 1.1.0", output)
        self.assertIn("Dry run: nothing was changed", output)
        self.assert_version("1.0.0")
        self.assertEqual(list(BACKUPS.iterdir()), [])

    def test_healthy_update_is_kept(self):
        self.offer(DEMO.replace("Send", "Send message"))
        code, output = self.run_tool("--apply")
        self.assertEqual(code, 0, output)
        self.assert_version("1.1.0")

    def test_skipped_plugin_is_left_alone(self):
        self.offer(DEMO)
        code, output = self.run_tool("--apply", skip="demo-form")
        self.assertEqual(code, 0)
        self.assertIn("in the skip list", output)
        self.assert_version("1.0.0")


    def test_update_that_does_not_install(self):
        self.offer(DEMO)
        (OFFERS / "demo-form.zip").unlink()
        code, output = self.run_tool("--apply")
        self.assertEqual(code, 1)
        self.assertRegex(output, "NOT UPDATED, still 1.0.0: .*Download failed")
        self.assert_version("1.0.0")


class BrokenUpdates(UpdateTest):
    def test_fatal_error_when_the_plugin_loads(self):
        self.offer(DEMO + "\nthis_function_does_not_exist();\n")
        self.assert_rolled_back("WordPress does not load: .*this_function_does_not_exist")

    def test_fatal_error_only_on_the_pages(self):
        # WP-CLI loads this version without trouble: only a visitor meets the error.
        self.offer(DEMO + "\nadd_action( 'template_redirect', 'this_function_does_not_exist' );\n")
        self.assert_rolled_back("status 200 -> 500")

    def test_blank_page_with_status_200(self):
        self.offer(DEMO + "\nadd_action( 'template_redirect', function () { exit; } );\n")
        self.assert_rolled_back("blank or cut short: .* -> 0 bytes")

    def test_page_cut_short_with_status_200(self):
        # Everything is sent except the end of the page: no error, no log line, status 200.
        self.offer(DEMO + "\nadd_action( 'wp_footer', function () { exit; }, 1 );\n")
        self.assert_rolled_back("blank or cut short")

    def test_form_gone_from_the_page(self):
        self.offer(DEMO.replace(FORM, "<p>Form unavailable</p>"))
        self.assert_rolled_back("/contact/: forms 1 -> 0")

    def test_shortcode_no_longer_registered(self):
        # The page still answers 200, but visitors read "[demo_form]" instead of the form.
        self.offer(DEMO.replace("add_shortcode( 'demo_form'", "add_shortcode( 'demo_form_v2'"))
        self.assert_rolled_back(r"no longer registered: shortcode \[demo_form\]")

    def test_content_type_no_longer_registered(self):
        # No page we look at changes, but every message disappears from the dashboard.
        self.offer(DEMO.replace("'demo_message'", "'demo_msg'"))
        self.assert_rolled_back("no longer registered: post type demo_message")

    def test_plugin_that_switches_itself_off(self):
        self.offer(DEMO + """
add_action( 'init', function () {
	require_once ABSPATH . 'wp-admin/includes/plugin.php';
	deactivate_plugins( plugin_basename( __FILE__ ) );
} );
""")
        self.assert_rolled_back("no longer active: demo-form")

    def test_fatal_error_that_only_the_log_shows(self):
        # It happens after the page has been sent, and the plugin turns off WordPress' error screen.
        self.offer(DEMO + """
add_filter( 'wp_fatal_error_handler_enabled', '__return_false' );
add_action( 'template_redirect', function () { register_shutdown_function( 'demo_form_sync' ); } );
function demo_form_sync() { this_function_does_not_exist(); }
""")
        self.assert_rolled_back("new in the PHP log: Fatal error: .*this_function_does_not_exist")


class RollbackLimits(UpdateTest):
    """Files go back, the database does not. These tests pin down what that means."""

    def migration(self, title):
        return f"""
add_action( 'init', function () {{
	global $wpdb;
	update_option( 'demo_form_title', {title} );
	update_post_meta( 1, 'demo_form_seen', 'yes' );
	$wpdb->query( 'CREATE TABLE IF NOT EXISTS wp_demo_log (entry text)' );
}} );
"""

    def test_database_changes_stay_and_are_reported(self):
        self.offer(DEMO.replace(FORM, "") + self.migration("'Write to us'"))
        output = self.assert_rolled_back("/contact/: forms 1 -> 0")
        self.assertIn("not undone in the database: option demo_form_title", output)
        self.assertIn("not undone in the database: column wp_demo_log.entry", output)
        self.assertEqual(wp("option", "get", "demo_form_title"), "Write to us")
        # Rows in ordinary tables stay changed as well, and the tool does not notice them.
        self.assertEqual(wp("post", "meta", "get", "1", "demo_form_seen"), "yes")
        self.assertNotIn("demo_form_seen", output)

    def test_old_version_that_cannot_live_with_the_new_data(self):
        # The new version stores a list where the old one expects text, and the old one dies of it.
        self.offer(DEMO.replace(FORM, "") + self.migration("array( 'en' => 'Write to us' )"))
        code, output = self.run_tool("--apply")
        self.assertEqual(code, 3)
        self.assertRegex(output, "STILL BROKEN: .*/contact/")
        self.assertIn("not undone in the database: option demo_form_title", output)
        self.assert_version("1.0.0")

    def test_rollback_that_cannot_be_done(self):
        # The worst case: the update also destroys the backup. It must not look like a normal stop.
        self.offer(DEMO + """
array_map( 'unlink', glob( '/var/backups/site/*/plugins.tar.gz' ) );
this_function_does_not_exist();
""")
        code, output = self.run_tool("--apply")
        self.assertEqual(code, 3)
        self.assertIn("STILL BROKEN: could not put demo-form 1.0.0 back, do it by hand from", output)


class NothingIsTouched(UpdateTest):
    """When the tool cannot trust the backup or the starting point, it must not update at all."""

    def assert_stopped(self, code, output, reason):
        self.assertEqual(code, 2)
        self.assertRegex(output, f"STOPPED: .*{reason}")
        self.assert_version("1.0.0")

    def test_database_dump_cut_short(self):
        # A "wp" that loses the second half of the dump and still reports success,
        # as "mysqldump | gzip" does when mysqldump dies.
        fake = Path(tempfile.mkdtemp()) / "wp"
        self.addCleanup(shutil.rmtree, fake.parent)
        fake.write_text("""#!/bin/bash
if [[ " $* " == *" db export "* ]]; then wp "$@" | head -n 60; else wp "$@"; fi
""")
        fake.chmod(0o755)
        self.offer(DEMO)
        code, output = self.run_tool("--apply", wp_command=fake)
        self.assert_stopped(code, output, "the database backup")

    def test_site_already_broken(self):
        (PLUGIN / "demo-form.php").write_text(DEMO + "\nadd_action( 'wp_footer', function () { exit; }, 1 );\n")
        time.sleep(3)
        self.offer(DEMO)
        code, output = self.run_tool("--apply")
        self.assert_stopped(code, output, "the home page is already broken")


class Interruptions(UpdateTest):
    def test_killed_before_the_checks_are_over(self):
        self.offer(DEMO.replace(FORM, ""))
        process = self.start("--apply", settle_seconds=60)
        for _ in range(60):
            if self.installed("1.1.0"):
                break
            time.sleep(0.5)
        time.sleep(2)  # now the new version is live and the tool is waiting to look at the pages
        self.assert_version("1.1.0")
        process.send_signal(signal.SIGTERM)
        output = process.communicate(timeout=30)[0]
        print(f"\n{output}")
        self.assertEqual(process.returncode, 2)
        self.assert_version("1.0.0")


class AlarmEmails(UpdateTest):
    COMMAND = ("--context=admin", "eval", "echo 1;")

    def setUp(self):
        super().setUp()
        (PLUGIN / "demo-form.php").write_text(DEMO + "\nthis_function_does_not_exist();\n")
        wp("--skip-plugins", "option", "delete", "recovery_mode_email_last_sent")  # it sends one a day
        MAIL_LOG.unlink(missing_ok=True)

    def test_wordpress_sends_one_when_we_do_nothing_about_it(self):
        subprocess.run(["wp", f"--path={WORDPRESS}", *self.COMMAND], capture_output=True, check=False)
        self.assertIn("Technical Issue", MAIL_LOG.read_text())

    def test_our_commands_do_not_alarm_the_site_owner(self):
        result = WordPress(WORDPRESS, ["wp"]).run(*self.COMMAND)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(MAIL_LOG.exists())


if __name__ == "__main__":
    unittest.main()
