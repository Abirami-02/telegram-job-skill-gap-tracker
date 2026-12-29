import math
import time
from collections import defaultdict, deque


class RateLimiter:
    """Sliding-window limit per user, held in memory."""

    def __init__(self, limit: int, window: int, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.used: dict[int, deque[float]] = defaultdict(deque)

    def acquire(self, user_id: int) -> int:
        """Return 0 and count the request, or the seconds left to wait.

        There is no await between the check and the count, so concurrent
        asyncio tasks cannot slip past the limit.
        """
        now = self.clock()
        times = self.used[user_id]
        while times and now - times[0] >= self.window:
            times.popleft()
        if len(times) >= self.limit:
            return max(1, math.ceil(self.window - (now - times[0])))
        times.append(now)
        return 0
