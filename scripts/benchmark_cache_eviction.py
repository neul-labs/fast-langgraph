"""Time new-key puts on full caches after `uv run maturin develop --release`."""

from statistics import median
from time import perf_counter_ns

from fast_langgraph import RustFunctionCache, RustLLMCache, RustTTLCache

PUTS = 1_000
REPEATS = 7


def measure_put(cache_type, size: int) -> float:
    keys = [str(i) for i in range(size + PUTS)]
    if cache_type is not RustLLMCache:
        keys = [(key,) for key in keys]
    initial, fresh = keys[:size], keys[size:]

    samples = []
    for _ in range(REPEATS):
        cache = cache_type(max_size=size)
        for key in initial:
            cache.put(key, 1)

        start = perf_counter_ns()
        for key in fresh:
            cache.put(key, 1)
        samples.append((perf_counter_ns() - start) / PUTS)
        assert cache.stats()["size"] == size
    return median(samples)


if __name__ == "__main__":
    print(f"Median of {REPEATS} batches of {PUTS} full-cache puts")
    for cls in (RustFunctionCache, RustTTLCache, RustLLMCache):
        for capacity in (1_000, 10_000):
            ns = measure_put(cls, capacity)
            print(f"{cls.__name__} size={capacity}: {ns:.1f} ns/put")
