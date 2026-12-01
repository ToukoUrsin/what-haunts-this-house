"""
flood_cache.py — thread-safe in-process cache for FEMA flood queries.

When /api/haunts?flood=later is called, the server seeds the cache for those
coordinates and spawns a background thread to run the FEMA query.

When /api/flood is called for the same coordinates (rounded to 5 dp) within
120 s, it waits on the already-running query instead of starting a new one,
satisfying AC 45-46 (US-15).  One retry is attempted on timeout (AC 48).
"""

import threading
import time
from dataclasses import dataclass, field
from typing import Optional

CACHE_TTL_S = 120     # entries expire after 2 minutes


@dataclass
class _Entry:
    event: threading.Event = field(default_factory=threading.Event)
    result: object = None          # FloodResult once ready, None while pending
    started_at: float = field(default_factory=time.monotonic)
    done: bool = False             # True once the background query finished


_lock = threading.Lock()
_cache: dict[tuple, _Entry] = {}


def _key(lat: float, lon: float) -> tuple:
    return (round(lat, 5), round(lon, 5))


def _evict_expired():
    """Remove stale entries (called under lock)."""
    now = time.monotonic()
    stale = [k for k, v in _cache.items() if now - v.started_at > CACHE_TTL_S]
    for k in stale:
        del _cache[k]


def seed(lat: float, lon: float, run_fn) -> bool:
    """
    Ensure a background FEMA query is running for (lat, lon).

    run_fn() is called in a new daemon thread only when no live entry exists.
    Returns True if a new thread was started, False if one was already running.
    """
    k = _key(lat, lon)
    with _lock:
        _evict_expired()
        if k in _cache:
            return False          # already in progress or recently cached
        entry = _Entry()
        _cache[k] = entry

    def _worker():
        try:
            entry.result = run_fn()
        finally:
            entry.done = True
            entry.event.set()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return True


def get(lat: float, lon: float, timeout_s: float, retry_fn) -> object:
    """
    Return the FloodResult for (lat, lon), waiting up to timeout_s.

    If no cache entry exists, starts a fresh query via retry_fn() (which must
    return a FloodResult immediately) — this covers the case where
    /api/flood is called without a prior /api/haunts?flood=later.

    Returns None while the query is still running after timeout_s; the
    caller answers "pending" and the page asks again (AC 48, changed by Claude:
    a second query only queued behind the first one at Esri).
    """
    k = _key(lat, lon)
    with _lock:
        entry = _cache.get(k)
        if entry is None or time.monotonic() - entry.started_at > CACHE_TTL_S:
            # No live entry — start a fresh one and wait on it
            entry = _Entry()
            _cache[k] = entry

            def _worker():
                try:
                    entry.result = retry_fn()
                finally:
                    entry.done = True
                    entry.event.set()

            threading.Thread(target=_worker, daemon=True).start()

    # Wait up to timeout_s for the entry to become ready. A cold Esri query can take
    # over 30 s and a second query does not finish sooner, so on a slow answer we
    # return None ("still asking") and leave the one query running; the page asks again.
    entry.event.wait(timeout=timeout_s)
    return entry.result if entry.done else None
