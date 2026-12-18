"""Fetches pages and compares them with how they were before the update."""

import html
import http.client
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

# PHP messages printed into the page, and the box WordPress shows after a fatal error.
# "wp-die-message" is a CSS class, so it is the same in every language.
ERRORS = re.compile(rb"<b>(?:Fatal error|Parse error|Warning|Notice|Deprecated)</b>:|wp-die-message")


@dataclass(frozen=True)
class Page:
    status: int  # 0 when the server did not answer
    size: int
    complete: bool  # the closing </html> is there
    errors: int
    forms: int
    scripts: int
    stylesheets: int
    title: str


def fetch(url):
    # The extra parameter makes page caches build the page again instead of serving an old copy.
    url += f"{'&' if '?' in url else '?'}careful-update={time.time_ns()}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; wp-careful-update)"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return describe(response.status, response.read())
    except urllib.error.HTTPError as error:
        return describe(error.code, error.read())
    except (OSError, http.client.HTTPException):
        return describe(0, b"")


def describe(status, body):
    def count(pattern):
        return len(re.findall(pattern, body, re.IGNORECASE))

    title = re.search(rb"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    return Page(
        status=status,
        size=len(body),
        complete=b"</html>" in body.lower(),
        errors=len(ERRORS.findall(body)),
        forms=count(rb"<form\b"),
        scripts=count(rb"<script\b"),
        stylesheets=count(rb"rel=.stylesheet"),
        title=html.unescape(" ".join(title[1].decode("utf-8", "replace").split())) if title else "",
    )


def compare(before, after):
    """Return what got worse, as a list of short sentences. An empty list means no regression."""
    if after.status != before.status:
        return [f"status {before.status} -> {after.status or 'no answer'}"]
    problems = []
    if before.complete and not after.complete:
        problems.append(f"blank or cut short: no closing </html>, {before.size} -> {after.size} bytes")
    elif after.size < before.size / 2:
        problems.append(f"less than half the size: {before.size} -> {after.size} bytes")
    if after.errors > before.errors:
        problems.append("PHP error or warning visible in the page")
    if after.forms < before.forms:
        problems.append(f"forms {before.forms} -> {after.forms}")
    # Plugins do add and drop a few assets between versions: only a collapse is suspicious.
    if after.scripts < before.scripts / 2:
        problems.append(f"scripts {before.scripts} -> {after.scripts}")
    if after.stylesheets < before.stylesheets / 2:
        problems.append(f"stylesheets {before.stylesheets} -> {after.stylesheets}")
    if after.title != before.title:
        problems.append(f"title '{before.title}' -> '{after.title}'")
    return problems
