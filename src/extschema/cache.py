"""Bounded store for assembled request results.

The key of an entry is everything that decides the answer's content: the
target, the score floor and the limit.  When the store is full the oldest
resident is dropped, so a burst of distinct requests cannot grow it without
bound.  The eviction order is deterministic, so a replay of the same request
stream leaves the store in the same state.

Values are handed back exactly as they were stored; callers must not mutate
them, and the pipeline keeps private copies so a caller that does edit its own
copy cannot disturb a later answer.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec["profile"], spec["min_score"], spec["limit"])

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return
        if self.capacity <= 0:
            return
        while len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
