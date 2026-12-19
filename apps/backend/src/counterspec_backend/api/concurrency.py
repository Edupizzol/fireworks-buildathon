"""In-process request concurrency bound for the stateless analysis API."""


class ConcurrencyGate:
    """Reject excess in-flight requests immediately instead of queueing billable work.

    The gate is only touched from the event loop, so incrementing and checking the
    counter between awaits is atomic without a lock.
    """

    def __init__(self, limit: int) -> None:
        if limit < 1:
            raise ValueError("Concurrency limit must be positive")
        self.limit = limit
        self.active = 0

    def try_acquire(self) -> bool:
        if self.active >= self.limit:
            return False
        self.active += 1
        return True

    def release(self) -> None:
        if self.active <= 0:
            raise RuntimeError("Concurrency gate released without an active request")
        self.active -= 1
