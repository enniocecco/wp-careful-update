"""Reads the configuration file of one site."""

import configparser
import shlex
from dataclasses import dataclass
from pathlib import Path

from careful_update import Stop

DEFAULTS = {
    "wp_command": "wp",
    "extra_pages": "",
    "php_logs": "",
    "skip": "",
    "hold_major": "woocommerce elementor",
    "package_hosts": "downloads.wordpress.org",
    "settle_seconds": "3",
}
REQUIRED = {"path", "backup_dir"}


@dataclass(frozen=True)
class Config:
    path: Path
    backup_dir: Path
    wp_command: list
    extra_pages: list
    php_logs: list
    skip: list
    hold_major: list
    package_hosts: list
    settle_seconds: float


def load(filename):
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(filename, encoding="utf-8") as file:
            parser.read_file(file)
        given = dict(parser["site"])
    except (OSError, configparser.Error, KeyError) as error:
        raise Stop(f"cannot read the [site] section of {filename}: {error}") from error

    # A misspelled "skip" must not end in updating the plugin it was meant to protect.
    unknown = given.keys() - DEFAULTS.keys() - REQUIRED
    missing = REQUIRED - given.keys()
    if unknown or missing:
        raise Stop(f"{filename}: unknown settings {sorted(unknown)}, missing settings {sorted(missing)}")

    values = {**DEFAULTS, **given}
    config = Config(
        path=Path(values["path"]).resolve(),
        backup_dir=Path(values["backup_dir"]).resolve(),
        wp_command=shlex.split(values["wp_command"]),
        extra_pages=values["extra_pages"].split(),
        php_logs=[Path(name) for name in values["php_logs"].split()],
        skip=values["skip"].split(),
        hold_major=values["hold_major"].split(),
        package_hosts=values["package_hosts"].split(),
        settle_seconds=float(values["settle_seconds"]),
    )
    # The backup holds a full database dump: under the web root anyone could download it.
    if config.backup_dir.is_relative_to(config.path):
        raise Stop("backup_dir is inside the WordPress folder, where the web server could publish it")
    return config
