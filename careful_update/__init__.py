"""Update WordPress plugins one at a time and undo the updates that break the site."""


class Stop(Exception):
    """The run cannot start, or cannot go on. The message is for the person who reads the output."""


class RollbackFailed(Exception):
    """A broken update could not be undone: the worst case, never to be mistaken for a simple stop."""
