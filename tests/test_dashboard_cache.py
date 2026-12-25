"""Tests for the shared Dashboard TTL cache."""

from __future__ import annotations

from vlp.dashboard.cache import get_cached, invalidate_cache


def test_cache_hits_force_refresh_and_prefix_invalidation() -> None:
    invalidate_cache()
    calls = 0

    def loader() -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"count": calls}

    first = get_cached("studio_series:a", loader, ttl=60.0)
    second = get_cached("studio_series:a", loader, ttl=60.0)
    assert first == {"count": 1}
    assert second == {"count": 1}
    assert calls == 1

    # Returned copy must not mutate cached value
    second["count"] = 999
    assert get_cached("studio_series:a", loader, ttl=60.0) == {"count": 1}

    # Explicit force bypasses cache
    assert get_cached("studio_series:a", loader, ttl=60.0, force=True) == {"count": 2}
    assert calls == 2

    # Prefix invalidation drops only matching entries
    get_cached("prep_catalog:a", loader, ttl=60.0)
    assert invalidate_cache("studio_series:") == 1
    assert get_cached("prep_catalog:a", loader, ttl=60.0) == {"count": 3}
    assert get_cached("studio_series:a", loader, ttl=60.0) == {"count": 4}
    invalidate_cache()
