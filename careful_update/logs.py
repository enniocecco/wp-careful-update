"""Finds PHP fatal errors that appeared in the logs after a given moment."""

import re

from careful_update import Stop

FATAL = re.compile(r"PHP ((?:Fatal|Parse) error: .*)")
HISTORY = 5_000_000  # how many bytes before the mark are read to learn the old errors


def mark(paths):
    """Remember where each log ends now."""
    marks = {}
    for path in paths:
        try:
            with open(path, "rb") as log:
                marks[path] = log.seek(0, 2)
        except OSError as error:
            raise Stop(f"cannot read the PHP log: {error}") from error
    return marks


def new_fatals(marks):
    """Fatal errors written after the mark, without those the site was already logging before it."""
    found = []
    for path, end in marks.items():
        with open(path, "rb") as log:
            if log.seek(0, 2) < end:  # the log was rotated: all of it is new
                end = 0
            log.seek(max(0, end - HISTORY))
            old = signatures(log.read(min(end, HISTORY)))
            new = signatures(log.read())
        found += [line for line in new if line not in old]
    return found


def signatures(text):
    """Fatal errors without the parts that change every time: date, process, referer, byte counts."""
    lines = []
    for line in FATAL.findall(text.decode("utf-8", "replace")):
        line = re.sub(r"\d+ bytes", "N bytes", line.split(", referer:")[0])
        lines.append(" ".join(line.split())[:300])
    return list(dict.fromkeys(lines))
