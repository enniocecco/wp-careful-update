"""Decides which of the offered updates to install."""

from urllib.parse import urlsplit


def reason_to_skip(plugin, config):
    """Return why this update should be left alone, or an empty string to go ahead."""
    slug = plugin["slug"]
    if slug in config.skip:
        return "in the skip list"
    # Paid plugins bring their own update server: often no package at all without a licence.
    host = urlsplit(plugin["package"] or "").hostname or "no package offered"
    if host not in config.package_hosts:
        return f"package from an unlisted source ({host})"
    if plugin["needs"]:
        return f"needs {plugin['needs']}"
    if slug in config.hold_major and major(plugin["version"]) != major(plugin["new_version"]):
        return "major version jump, left to a person"
    return ""


def major(version):
    return version.split(".")[0]
