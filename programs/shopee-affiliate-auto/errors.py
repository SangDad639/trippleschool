"""Errors a service connector raises to the queue."""


class ServiceError(Exception):
    def __init__(self, kind, message, *, nothing_sent=False, account=None, wait=None, withdrawn=False,
                 offline=False):
        super().__init__(message)
        self.kind = kind
        # Which account to hold, when it is not the one the step was using (e.g. "codex").
        self.account = account
        # Set only when a post certainly never reached the service. Without it a failed post is
        # treated as possibly public, and is looked for before anything is sent again.
        self.nothing_sent = nothing_sent
        # Seconds until it is worth looking again: something else is busy. Waiting is not a failed try.
        self.wait = wait
        # Stopped right before sending because it is no longer wanted (cancelled, too late, already posted).
        self.withdrawn = withdrawn
        # The internet was gone, so what the step saw says nothing about the service. Comes with ``wait``.
        self.offline = offline
