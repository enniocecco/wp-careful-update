"""Makes the backup, proves it is usable, and puts a single plugin back from it."""

import gzip
import re
import shutil
import tarfile
import tempfile
import zlib
from pathlib import Path

from careful_update import Stop
from careful_update.wordpress import error_line

DATABASE = "database.sql.gz"
PLUGINS = "plugins.tar.gz"


def create(wp, plugins_dir, folder):
    """Back up the database and the plugins folder. Raise Stop unless both read back well."""
    tables = wp.run("db", "tables", "--all-tables-with-prefix").stdout.decode().split()
    try:
        with tempfile.TemporaryFile(dir=folder) as raw, gzip.open(folder / DATABASE, "wb") as dump:
            result = wp.run("db", "export", "-", "--single-transaction", stdout=raw)
            if result.returncode != 0:
                raise Stop(f"the database export failed: {error_line(result)}")
            raw.seek(0)
            shutil.copyfileobj(raw, dump)
        with tarfile.open(folder / PLUGINS, "w:gz") as tar:
            tar.add(plugins_dir, arcname=".")
    except OSError as error:  # no space left, unreadable file...
        raise Stop(f"the backup could not be written: {error}") from error
    verify_database(folder / DATABASE, tables)
    files = verify_plugins(folder / PLUGINS, plugins_dir)
    return f"{len(tables)} tables, {files} plugin files"


def verify_database(dump, tables):
    """A dump that stopped half way still looks like SQL: check its end, and every table."""
    found = set()
    last = b""
    try:
        with gzip.open(dump, "rb") as file:
            for line in file:
                last = line.strip() or last
                if line.startswith((b"CREATE TABLE", b"/*!50001 ")):  # the second form is for views
                    found.update(re.findall(rb"^[^`]*(?:TABLE|VIEW)[^`]*`([^`]+)`", line))
    except (OSError, EOFError, zlib.error) as error:
        raise Stop(f"the database backup cannot be read back: {error}") from error
    missing = [name for name in tables if name.encode() not in found]
    if not tables or missing:
        raise Stop(f"the database backup lacks these tables: {' '.join(missing) or 'all'}")
    if not last.startswith(b"-- Dump completed"):
        raise Stop("the database backup is cut short: it lacks the closing line of the dump")


def verify_plugins(archive, plugins_dir):
    """Compare the archive with the folder, byte by byte. Return the number of files."""
    files = {str(path.relative_to(plugins_dir)) for path in plugins_dir.rglob("*") if path.is_file()}
    unproven = set(files)
    try:
        with tarfile.open(archive) as tar:
            for member in tar:
                name = str(Path(member.name))
                if member.isfile() and tar.extractfile(member).read() == (plugins_dir / name).read_bytes():
                    unproven.discard(name)
    except (OSError, EOFError, zlib.error, tarfile.TarError) as error:
        raise Stop(f"the plugins backup cannot be read back: {error}") from error
    if unproven:
        raise Stop(f"{len(unproven)} plugin files are missing or different in the backup")
    return len(files)


def restore_plugin(folder, plugins_dir, plugin_file):
    """Put one plugin back exactly as it was. The broken copy is kept next to the backup."""
    entry = Path(plugin_file).parts[0]  # "akismet/akismet.php" is a folder, "hello.php" a single file
    live = plugins_dir / entry
    # Unpack on the same disk first, so that the swap is two quick renames.
    with tempfile.TemporaryDirectory(dir=plugins_dir.parent, prefix=".careful-update-") as temporary:
        stage = Path(temporary)
        with tarfile.open(folder / PLUGINS) as tar:
            tar.extraction_filter = lambda member, path: member  # our own archive: keep modes as they were
            tar.extractall(stage, [m for m in tar if Path(m.name).parts[:1] == (entry,)])
        if live.exists():
            live.rename(stage / "broken")
        (stage / entry).rename(live)
        if (stage / "broken").exists():
            shutil.move(stage / "broken", folder / f"broken-{entry}")
