"""Takes the reference picture of a healthy site and finds what changed for the worse."""

import time

from careful_update import Stop, logs, pages


def reference_pages(site, config):
    """Fetch the pages to compare with later. Raise Stop if the home page is not healthy to begin with."""
    reference = {url: pages.fetch(url) for url in [*site["pages"], *config.extra_pages]}
    home = reference[site["pages"][0]]
    if home.status != 200 or not home.complete or home.errors:
        raise Stop(
            f"the home page is already broken, there is no healthy state to compare with: "
            f"status {home.status or 'no answer'}, {home.size} bytes, "
            f"{'ends' if home.complete else 'does not end'} with </html>, {home.errors} PHP errors"
        )
    return reference


def find_problems(wp, before, reference, log_marks, config):
    """Return what got worse since the probe `before` and the `reference` pages. Nothing is an empty list."""

    def problems_in_log():
        return [f"new in the PHP log: {line}" for line in logs.new_fatals(log_marks)]

    # From the command line first: a plugin that kills WordPress is found here in a second,
    # and can be removed without spending time on the pages.
    try:
        now = wp.probe()
    except Stop as error:
        return [str(error), *problems_in_log()]
    gone = set(before["registered"]) - set(now["registered"])
    switched_off = active_plugins(before) - active_plugins(now)
    problems = [f"no longer registered: {name}" for name in sorted(gone)]
    problems += [f"no longer active: {slug}" for slug in sorted(switched_off)]

    # The web server keeps compiled PHP in memory (opcache) and looks for changed files every
    # 2 seconds by default: without this pause we would be checking the old version.
    time.sleep(config.settle_seconds)
    for url, page in reference.items():
        problems += [f"{url}: {change}" for change in pages.compare(page, pages.fetch(url))]
    return problems + problems_in_log()


def active_plugins(site):
    return {plugin["slug"] for plugin in site["plugins"] if plugin["active"]}
