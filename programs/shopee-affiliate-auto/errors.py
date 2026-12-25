"""Errors a service connector raises to the queue."""


class ServiceError(Exception):
    def __init__(self, kind, message, *, nothing_sent=False, account=None):
        super().__init__(message)
        self.kind = kind
        # Which account to hold, when it is not the one the step was using (e.g. "codex").
        self.account = account
        # Set only when a post certainly never reached the service. Without it a failed post is
        # treated as possibly public, and is looked for before anything is sent again.
        self.nothing_sent = nothing_sent
