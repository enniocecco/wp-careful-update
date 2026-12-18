"""Everything we ask WordPress goes through WP-CLI, and through this file."""

import json
import subprocess
from pathlib import Path

from careful_update import Stop

PROBE = (Path(__file__).parent / "probe.php").read_bytes()
MARKER = b"CAREFUL-UPDATE "

# After a fatal error in an admin context WordPress emails the administrator that the site "is
# experiencing a technical issue". We look for such errors on purpose, so ours must not alarm anyone.
# The documented constant, WP_DISABLE_FATAL_ERROR_HANDLER, is not enough: WP-CLI 3 overrides it.
NO_ALARM_EMAIL = (
    "--exec=WP_CLI::add_wp_hook( 'wp_fatal_error_handler_enabled', function () { return false; }, 99 );"
)


class WordPress:
    def __init__(self, path, command):
        self.command = [*command, f"--path={path}", NO_ALARM_EMAIL]

    def run(self, *args, stdin=b"", stdout=subprocess.PIPE):
        try:
            return subprocess.run(
                [*self.command, *args], input=stdin, stdout=stdout, stderr=subprocess.PIPE, timeout=900
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Stop(f"WP-CLI did not run: {error}") from error

    def probe(self, *flags):
        """Load WordPress, with all its plugins unless told otherwise, and return what probe.php prints."""
        result = self.run("eval-file", "-", *flags, stdin=PROBE)
        for line in result.stdout.splitlines():
            if line.startswith(MARKER):
                return json.loads(line[len(MARKER):])
        raise Stop(f"WordPress does not load: {error_line(result)}")


def error_line(result):
    """The part of the output that explains a failed command, without the PHP stack trace."""
    output = (result.stderr + b"\n" + (result.stdout or b"")).decode("utf-8", "replace")
    for line in output.splitlines():
        if any(sign in line for sign in ("Uncaught", "Allowed memory", "syntax error", "Fatal error")):
            return line.strip()[:300]
    # WP-CLI ends with a generic "Error: No plugins updated" and gives the reason just above it.
    text = (result.stderr.strip() or result.stdout or b"").decode("utf-8", "replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " / ".join(lines)[-300:] or f"no output, exit code {result.returncode}"
