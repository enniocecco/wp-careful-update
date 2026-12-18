"""Command line: look at the site, back it up, update one plugin at a time, undo what breaks."""

import argparse
import signal
import sys
import tarfile
import time
from pathlib import Path

from careful_update import RollbackFailed, Stop, backup, checks, config, logs, plan
from careful_update.wordpress import WordPress, error_line

# Exit codes, for cron and scripts.
OK = 0
NOT_UPDATED = 1  # an update was undone or did not install: its files are as they were before
STOPPED = 2  # an error ended the run: no unchecked update was left in place
STILL_BROKEN = 3  # the rollback was not enough: someone has to look at the site now


def main():
    parser = argparse.ArgumentParser(
        prog="wp-careful-update",
        description="Update WordPress plugins one at a time and undo the updates that break the site.",
    )
    parser.add_argument("config", help="configuration file of the site, see example.ini")
    parser.add_argument("--apply", action="store_true", help="back up and update; without it nothing is changed")
    arguments = parser.parse_args()

    sys.stdout.reconfigure(line_buffering=True)  # show progress even when the output goes to a file
    # "kill" and a lost SSH session behave like Ctrl-C, so that they too undo an unchecked update.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:  # ignored on purpose under nohup
        signal.signal(signal.SIGHUP, signal.default_int_handler)
    try:
        return run(config.load(arguments.config), arguments.apply)
    except (Stop, OSError) as error:
        print(f"STOPPED: {error}")
    except KeyboardInterrupt:
        print("STOPPED: interrupted")
    except RollbackFailed as error:
        print(f"STILL BROKEN: {error}")
        return STILL_BROKEN
    return STOPPED


def run(settings, apply):
    wp = WordPress(settings.path, settings.wp_command)
    site = wp.probe()
    if site["multisite"]:
        raise Stop("multisite networks are not supported")
    logs.mark(settings.php_logs)  # fails now, not half way, if a log cannot be read
    reference = checks.reference_pages(site, settings)
    print_site(site, reference, settings)
    updates = print_plan(site, settings)
    if not updates:
        return OK
    if not apply:
        print("\nDry run: nothing was changed. Add --apply to back up and update.")
        return OK

    plugins_dir = Path(site["plugins_dir"])
    folder = settings.backup_dir / time.strftime("%Y-%m-%d-%H%M%S")
    folder.mkdir(parents=True, mode=0o700)
    print(f"\nBackup in {folder}")
    print(f"  read back and verified: {backup.create(wp, plugins_dir, folder)}")

    for plugin in updates:
        result = update(wp, plugin, plugins_dir, folder, reference, settings)
        if result == STILL_BROKEN:
            print("\nStopped here: THE SITE NEEDS A PERSON NOW.")
            return result
        if result == NOT_UPDATED:
            print("\nStopped here: the updates after this one were not tried.")
            print(f"To go on without this one, add {plugin['slug']} to skip in the configuration.")
            return result
    print("\nDone.")
    return OK


def update(wp, plugin, plugins_dir, folder, reference, settings):
    print(f"\n{describe(plugin)}")
    before = wp.probe()
    log_marks = logs.mark(settings.php_logs)
    try:
        output = wp.run("plugin", "update", plugin["slug"])
        problems = checks.find_problems(wp, before, reference, log_marks, settings)
    except BaseException:  # Ctrl-C included: never leave behind an update that was not checked
        put_back(wp, plugin, plugins_dir, folder, settings)
        print(f"  interrupted during the checks: put {plugin['version']} back")
        raise

    if not problems:
        # Read the version instead of trusting the exit code: when another plugin redirects and
        # exits (WooCommerce does, right after its activation) WP-CLI reports success and did nothing.
        installed = wp.run("plugin", "get", plugin["slug"], "--field=version").stdout.decode().strip()
        if installed != plugin["new_version"]:
            print(f"  NOT UPDATED, still {installed}: {error_line(output)}")
            return NOT_UPDATED
        print("  ok")
        return OK

    print_list("BROKEN", problems)
    put_back(wp, plugin, plugins_dir, folder, settings)
    log_marks = logs.mark(settings.php_logs)
    problems = checks.find_problems(wp, before, reference, log_marks, settings)
    if problems:
        print(f"  put {plugin['version']} back, but the site is still not as before:")
        print_list("STILL BROKEN", problems)
    else:
        print(f"  ROLLED BACK to {plugin['version']}, checked again: same as before the update")

    # Files are back, the database is not: say what the new version left there.
    changed = database_changes(wp, before["database"])
    if changed:
        print_list("not undone in the database", changed)
        print(f"  {folder / backup.DATABASE} has the old values, but importing")
        print("  it also discards everything written since: orders, comments, messages.")
    return STILL_BROKEN if problems else NOT_UPDATED


def database_changes(wp, old):
    try:
        new = wp.probe("--skip-plugins", "--skip-themes")["database"]
    except Stop as error:
        return [f"unknown ({error})"]
    return sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))


def put_back(wp, plugin, plugins_dir, folder, settings):
    try:
        backup.restore_plugin(folder, plugins_dir, plugin["file"])
        # Left behind when WordPress is killed in the middle of an update: it answers 503 to everyone.
        (settings.path / ".maintenance").unlink(missing_ok=True)
    except (OSError, tarfile.TarError) as error:
        raise RollbackFailed(
            f"could not put {plugin['slug']} {plugin['version']} back, do it by hand from {folder}: {error}"
        ) from error
    if plugin["active"]:  # some plugins switch themselves off when they do not like what they find
        wp.run("plugin", "activate", plugin["slug"])


def print_site(site, reference, settings):
    print(f"WordPress {site['wordpress']}, PHP {site['php']}, {settings.path}")
    print("\nPages to compare with")
    for url, page in reference.items():
        print(f"  {page.status}  {page.size:>7} bytes  forms: {page.forms}  {url}")
    if not settings.php_logs:
        print("  No php_logs configured: fatal errors outside these pages will go unnoticed.")


def print_plan(site, settings):
    """Print what is on offer and return the updates to install."""
    print("\nUpdates on offer")
    updates = []
    for plugin in site["plugins"]:
        if not plugin["new_version"]:
            continue
        reason = plan.reason_to_skip(plugin, settings)
        if reason:
            print(f"  skip    {describe(plugin)}: {reason}")
        else:
            print(f"  update  {describe(plugin)}")
            updates.append(plugin)
    if not updates:
        print("  nothing to do")
    return updates


def describe(plugin):
    inactive = "" if plugin["active"] else " (inactive)"
    return f"{plugin['slug']}{inactive} {plugin['version']} -> {plugin['new_version']}"


def print_list(label, lines, limit=10):
    for line in lines[:limit]:
        print(f"  {label}: {line}")
    if len(lines) > limit:
        print(f"  {label}: and {len(lines) - limit} more")
