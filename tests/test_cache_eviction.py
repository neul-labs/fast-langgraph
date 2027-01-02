"""Eviction rules shared by the three in-memory caches."""

import pytest

from fast_langgraph import RustFunctionCache, RustLLMCache, RustTTLCache

pytestmark = pytest.mark.parametrize(
    "cache_type, keys",
    [
        (RustFunctionCache, (("a",), ("b",), ("c",))),
        (RustTTLCache, (("a",), ("b",), ("c",))),
        (RustLLMCache, ("a", "b", "c")),
    ],
)


def test_get_keeps_the_most_recent_key_even_with_fewer_hits(cache_type, keys):
    cache = cache_type(max_size=2)
    a, b, c = keys
    cache.put(a, 1)
    cache.put(b, 2)
    assert cache.get(a) == 1
    assert cache.get(a) == 1
    assert cache.get(b) == 2

    cache.put(c, 3)
    assert cache.get(a) is None
    assert cache.get(b) == 2
    assert cache.get(c) == 3
    stats = cache.stats()
    assert (stats["size"], stats["hits"], stats["misses"]) == (2, 5, 1)


@pytest.mark.parametrize("overwrite", [False, True], ids=["insert", "overwrite"])
def test_put_makes_a_key_most_recent(cache_type, keys, overwrite):
    cache = cache_type(max_size=2)
    a, b, c = keys
    cache.put(a, 1)
    if overwrite:
        cache.put(b, "old")
    assert cache.get(a) == 1

    cache.put(b, 2)
    assert cache.stats()["size"] == 2
    cache.put(c, 3)
    assert cache.get(a) is None
    assert cache.get(b) == 2
    assert cache.get(c) == 3


def test_zero_capacity_does_not_retain_entries(cache_type, keys):
    cache = cache_type(max_size=0)
    cache.put(keys[0], 1)
    assert cache.get(keys[0]) is None
    assert cache.stats()["size"] == 0
