"""Defensive utilities — boundary checks, safe operations, graceful degradation.

Provides helpers for common error-prone operations in memory systems:
- Safe division / averaging (handles empty collections)
- Bounded value clamping
- Safe datetime parsing
- Retry wrappers with exponential backoff
- Null-safe attribute access
"""
from __future__ import annotations

import functools
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")


def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Divide with zero-check, returning *default* if denominator is zero."""
    return numerator / denominator if denominator != 0 else default


def safe_mean(values: list[float], default: float = 0.0) -> float:
    """Compute mean with empty-list check."""
    return sum(values) / len(values) if values else default


def clamp(value: float, low: float, high: float) -> float:
    """Clamp *value* to [*low*, *high*]."""
    return max(low, min(high, value))


def safe_parse_iso(timestamp_str: str | None, default: Any = None) -> Any:
    """Safely parse ISO timestamp string; return *default* on failure."""
    if timestamp_str is None:
        return default
    from datetime import datetime
    try:
        return datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return default


def retry_on_error(
    max_attempts: int = 3,
    delay_sec: float = 0.1,
    backoff: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator: retry function on specified exceptions with exponential backoff.

    Example::

        @retry_on_error(max_attempts=3, exceptions=(ConnectionError,))
        def fetch_data(url: str) -> bytes:
            ...
    """

    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            current_delay = delay_sec
            for attempt in range(1, max_attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    if attempt == max_attempts:
                        raise
                    time.sleep(current_delay)
                    current_delay *= backoff
            raise RuntimeError("unreachable")  # pragma: no cover

        return wrapper

    return decorator


def get_in(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    """Safe nested dict access: ``get_in(d, "a", "b", "c")`` → ``d["a"]["b"]["c"]`` or *default*."""
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key, default)
        if current is default:
            return default
    return current


def truncate_text(text: str, max_length: int, suffix: str = "...") -> str:
    """Truncate *text* to *max_length* characters, appending *suffix* if truncated."""
    if len(text) <= max_length:
        return text
    return text[: max_length - len(suffix)] + suffix


def batch_iterable(items: list[T], batch_size: int) -> list[list[T]]:
    """Split *items* into chunks of *batch_size*."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    return [items[i : i + batch_size] for i in range(0, len(items), batch_size)]
