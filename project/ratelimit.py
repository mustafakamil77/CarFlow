"""Small cache-based fixed-window rate limiter for the public QR endpoints."""

from django.conf import settings
from django.core.cache import cache


def is_rate_limited(key, limit, window_seconds):
    """Count one hit for `key`; True once more than `limit` hits happen
    within `window_seconds`."""
    if not getattr(settings, "RATELIMIT_ENABLED", True):
        return False
    cache_key = f"ratelimit:{key}"
    if cache.add(cache_key, 1, timeout=window_seconds):
        return False
    try:
        count = cache.incr(cache_key)
    except ValueError:  # expired between add() and incr()
        cache.add(cache_key, 1, timeout=window_seconds)
        return False
    return count > limit
