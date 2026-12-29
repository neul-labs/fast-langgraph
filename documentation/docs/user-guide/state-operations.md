# State Operations

Fast-LangGraph provides optimized functions for state manipulation.

## langgraph_state_update

The primary function for efficient state updates in LangGraph patterns.

### Basic Usage

```python
from fast_langgraph import langgraph_state_update

current_state = {
    "messages": ["Hello"],
    "count": 1,
    "metadata": {"key": "value"}
}

updates = {
    "messages": ["World"],
    "count": 2
}

# Append to messages, replace other keys
new_state = langgraph_state_update(
    current_state,
    updates,
    append_keys=["messages"]
)

print(new_state)
# {
#     'messages': ['Hello', 'World'],
#     'count': 2,
#     'metadata': {'key': 'value'}
# }
```

### Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `current_state` | dict | The existing state |
| `updates` | dict | Updates to apply |
| `append_keys` | list[str] | Keys where values should be appended (not replaced) |

### Append vs Replace Behavior

```python
from fast_langgraph import langgraph_state_update

state = {"messages": [1, 2], "count": 0}
updates = {"messages": [3], "count": 5}

# Without append_keys: replace all
result = langgraph_state_update(state, updates, append_keys=[])
# {'messages': [3], 'count': 5}

# With append_keys: append to specified keys
result = langgraph_state_update(state, updates, append_keys=["messages"])
# {'messages': [1, 2, 3], 'count': 5}
```

### Performance

Both implementations shallow-copy the dictionary and append in place to the existing message list. Each starts from an independent deep copy of a **10-message** state, outside timing. Every pattern adds messages with 200-character content and ends with **10,010 messages**.

| Workload | Updates | Messages/update | Rust total | Python total | Python/Rust time ratio |
|----------|---------|-----------------|------------|--------------|------------------------|
| Quick | 1000 | 10 | 2.276 ms | 0.776 ms | **0.34x** |
| Medium | 100 | 100 | 0.596 ms | 0.208 ms | **0.35x** |
| Long | 20 | 500 | 0.468 ms | 0.098 ms | **0.21x** |

Measured on **2026-12-29** with **CPython 3.13.15** and a release build; times are medians per implementation over three runs, and ratios use those medians. Rust was slower for all three patterns: Python was **2.9–4.8x faster**. See [benchmark methodology](../development/benchmarks.md#sustained-state-updates) for the environment and scope.

## merge_dicts

Shallow dictionary merge.

```python
from fast_langgraph import merge_dicts

a = {"x": 1, "y": 2}
b = {"y": 3, "z": 4}

result = merge_dicts(a, b)
print(result)
# {'x': 1, 'y': 3, 'z': 4}
```

!!! note "Python Alternative"
    For simple cases, Python's `{**a, **b}` is equally fast (implemented in C). Use `merge_dicts` when you need consistent behavior across the codebase.

## deep_merge_dicts

Recursive dictionary merge for nested structures.

```python
from fast_langgraph import deep_merge_dicts

base = {
    "config": {
        "timeout": 30,
        "retries": 3,
        "endpoints": ["api1"]
    },
    "name": "app"
}

override = {
    "config": {
        "timeout": 60,
        "endpoints": ["api2"]
    }
}

result = deep_merge_dicts(base, override)
print(result)
# {
#     'config': {
#         'timeout': 60,
#         'retries': 3,
#         'endpoints': ['api2']
#     },
#     'name': 'app'
# }
```

### Merge Rules

| Base Type | Override Type | Result |
|-----------|---------------|--------|
| dict | dict | Recursive merge |
| list | list | Override (replace) |
| any | any | Override (replace) |

## merge_many_dicts

Merge a list of dictionaries left to right; later dictionaries override
earlier ones. Equivalent to folding `merge_dicts` over the list.

```python
from fast_langgraph import merge_many_dicts

result = merge_many_dicts([{"a": 1, "b": 1}, {"b": 2}, {"c": 3}])
# {'a': 1, 'b': 2, 'c': 3}

merge_many_dicts([])
# {}
```

Every item must be a dictionary; anything else raises `TypeError`
("All items must be dictionaries").

## states_equal

Check whether two state dictionaries hold the same keys with equal values,
for example to skip work when a node returns an unchanged state.

```python
from fast_langgraph import states_equal

states_equal({"count": 1}, {"count": 1})
# True

states_equal({"count": 1}, {"count": 2})
# False
```

Values are compared with `==`, so nested dictionaries and lists compare by
content. Dictionaries with different lengths or different keys are never
equal.

## get_state_diff

Return only the new and changed keys between two states, for example to
checkpoint just what a node changed.

```python
from fast_langgraph import get_state_diff

diff = get_state_diff(
    {"count": 1, "name": "a"},
    {"count": 2, "name": "a", "extra": True},
)
# {'count': 2, 'extra': True}
```

Removed keys are not reported: a key present in the old state but missing
from the new one does not appear in the diff. Identical states give `{}`.

## Common Patterns

### Building Agent State

```python
from fast_langgraph import langgraph_state_update

def agent_node(state):
    # Get LLM response
    response = llm.invoke(state["messages"])

    # Update state with new message
    return langgraph_state_update(
        state,
        {
            "messages": [response],
            "last_response": response.content
        },
        append_keys=["messages"]
    )
```

### Accumulating Results

```python
from fast_langgraph import langgraph_state_update

def search_node(state):
    results = search_engine.query(state["query"])

    return langgraph_state_update(
        state,
        {
            "search_results": results,
            "sources": [r.source for r in results]
        },
        append_keys=["sources"]  # Accumulate sources
    )
```

### Configuration Merging

```python
from fast_langgraph import deep_merge_dicts

default_config = {
    "llm": {
        "model": "gpt-4o-mini",
        "temperature": 0.7,
        "max_tokens": 1000
    },
    "retriever": {
        "k": 5,
        "threshold": 0.8
    }
}

user_config = {
    "llm": {
        "temperature": 0.2
    }
}

config = deep_merge_dicts(default_config, user_config)
# Merges user preferences while keeping defaults
```

### Batch State Updates

```python
from fast_langgraph import langgraph_state_update

def process_batch(state, items):
    """Process multiple items efficiently."""
    results = []
    for item in items:
        result = process_item(item)
        results.append(result)

    # Single state update for all results
    return langgraph_state_update(
        state,
        {
            "processed_items": results,
            "batch_count": state.get("batch_count", 0) + 1
        },
        append_keys=["processed_items"]
    )
```

## When to Use What

| Function | Use When |
|----------|----------|
| `langgraph_state_update` | LangGraph node updates with append patterns |
| `merge_dicts` | Simple key-value merging |
| `deep_merge_dicts` | Nested configuration merging |
| `merge_many_dicts` | Merging more than two dictionaries in order |
| `states_equal` | Checking whether a state changed at all |
| `get_state_diff` | Saving or logging only the keys that changed |
| `{**a, **b}` | One-off simple merges |

## Performance Considerations

### Measure Your Workload

The sustained append benchmark above found Python faster for all three update patterns. Large lists and many sequential updates do not by themselves guarantee a Rust speedup; profile your actual state and update sizes.

### Python Is Fine For

1. **Single operations** - One-off merges
2. **Simple state** - Flat dictionaries with few keys
3. **Infrequent updates** - State changes rarely

### Profiling State Operations

```python
from fast_langgraph.profiler import GraphProfiler
from fast_langgraph import langgraph_state_update

profiler = GraphProfiler()

with profiler.profile_run():
    state = {"messages": []}
    for i in range(1000):
        state = langgraph_state_update(
            state,
            {"messages": [f"msg-{i}"]},
            append_keys=["messages"]
        )

profiler.print_report()
```

## Next Steps

- [Profiling](profiling.md) - Measure performance
- [Benchmarks](../development/benchmarks.md) - Detailed comparisons
