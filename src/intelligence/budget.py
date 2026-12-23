"""Single-process V1 budget port. Share one instance across all attempts of a run."""
from threading import Lock
from uuid import uuid4


class RunBudget:
    def __init__(self, limit):
        if type(limit) is not int or limit < 0:
            raise ValueError("Invalid run token limit")
        self.limit = limit
        self.used = self.reserved = 0
        self._lock = Lock()
        self._keys = set()
        self._calls = {}

    def reserve(self, execution_id, call_index, limit):
        if (not isinstance(execution_id, str) or not execution_id or type(call_index) is not int
                or call_index < 0 or type(limit) is not int or limit <= 0):
            return None
        key = execution_id, call_index
        with self._lock:
            if key in self._keys or self.used + self.reserved + limit > self.limit:
                return None
            reservation = str(uuid4())
            self._keys.add(key)
            self.reserved += limit
            self._calls[reservation] = (limit, None)
            return reservation

    def settle(self, reservation, usage):
        with self._lock:
            limit, previous = self._calls[reservation]
            if previous and previous["status"] == "measured":
                return
            if usage["status"] == "measured":
                counts = usage["inputTokens"], usage["outputTokens"]
                if not all(type(n) is int and n >= 0 for n in counts):
                    raise ValueError("Invalid token usage")
                self.used += sum(counts)
                self.reserved -= limit
            self._calls[reservation] = (limit, usage.copy())
