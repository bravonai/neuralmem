"""Tests for defensive utilities — boundary checks, safe operations."""
from __future__ import annotations

import pytest

from neuralmem.core.defensive import (
    batch_iterable,
    clamp,
    get_in,
    retry_on_error,
    safe_divide,
    safe_mean,
    safe_parse_iso,
    truncate_text,
)


class TestSafeDivide:
    def test_normal_division(self):
        assert safe_divide(10, 2) == 5.0

    def test_zero_denominator(self):
        assert safe_divide(10, 0) == 0.0
        assert safe_divide(10, 0, default=float("inf")) == float("inf")

    def test_negative_values(self):
        assert safe_divide(-10, 2) == -5.0


class TestSafeMean:
    def test_normal_mean(self):
        assert safe_mean([1, 2, 3, 4, 5]) == 3.0

    def test_empty_list(self):
        assert safe_mean([]) == 0.0
        assert safe_mean([], default=None) is None

    def test_single_value(self):
        assert safe_mean([42]) == 42.0


class TestClamp:
    def test_within_range(self):
        assert clamp(5, 0, 10) == 5

    def test_below_range(self):
        assert clamp(-5, 0, 10) == 0

    def test_above_range(self):
        assert clamp(15, 0, 10) == 10

    def test_equal_bounds(self):
        assert clamp(5, 10, 10) == 10


class TestSafeParseIso:
    def test_valid_iso(self):
        from datetime import datetime, timezone

        result = safe_parse_iso("2024-01-15T10:30:00+00:00")
        assert isinstance(result, datetime)
        assert result.year == 2024

    def test_z_suffix(self):
        from datetime import datetime, timezone

        result = safe_parse_iso("2024-01-15T10:30:00Z")
        assert isinstance(result, datetime)

    def test_none_input(self):
        assert safe_parse_iso(None) is None

    def test_invalid_string(self):
        assert safe_parse_iso("not-a-date") is None

    def test_custom_default(self):
        assert safe_parse_iso("bad", default="fallback") == "fallback"


class TestRetryOnError:
    def test_success_no_retry(self):
        calls = 0

        @retry_on_error(max_attempts=3)
        def fn():
            nonlocal calls
            calls += 1
            return "ok"

        assert fn() == "ok"
        assert calls == 1

    def test_retry_then_success(self):
        calls = 0

        @retry_on_error(max_attempts=3, delay_sec=0.01)
        def fn():
            nonlocal calls
            calls += 1
            if calls < 3:
                raise RuntimeError("fail")
            return "ok"

        assert fn() == "ok"
        assert calls == 3

    def test_retry_exhausted(self):
        calls = 0

        @retry_on_error(max_attempts=2, delay_sec=0.01, exceptions=(ValueError,))
        def fn():
            nonlocal calls
            calls += 1
            raise ValueError("fail")

        with pytest.raises(ValueError):
            fn()
        assert calls == 2

    def test_wrong_exception_not_caught(self):
        calls = 0

        @retry_on_error(max_attempts=3, delay_sec=0.01, exceptions=(ValueError,))
        def fn():
            nonlocal calls
            calls += 1
            raise RuntimeError("fail")

        with pytest.raises(RuntimeError):
            fn()
        assert calls == 1


class TestGetIn:
    def test_nested_access(self):
        data = {"a": {"b": {"c": 42}}}
        assert get_in(data, "a", "b", "c") == 42

    def test_missing_key(self):
        data = {"a": {"b": {}}}
        assert get_in(data, "a", "b", "c") is None

    def test_non_dict_intermediate(self):
        data = {"a": "not-dict"}
        assert get_in(data, "a", "b") is None

    def test_custom_default(self):
        data = {}
        assert get_in(data, "x", default="missing") == "missing"


class TestTruncateText:
    def test_no_truncate(self):
        assert truncate_text("hello", 10) == "hello"

    def test_truncate(self):
        assert truncate_text("hello world", 8) == "hello..."

    def test_exact_length(self):
        assert truncate_text("hello", 5) == "hello"


class TestBatchIterable:
    def test_normal_batch(self):
        result = batch_iterable([1, 2, 3, 4, 5], 2)
        assert result == [[1, 2], [3, 4], [5]]

    def test_empty_list(self):
        assert batch_iterable([], 3) == []

    def test_batch_size_larger_than_list(self):
        assert batch_iterable([1, 2], 5) == [[1, 2]]

    def test_invalid_batch_size(self):
        with pytest.raises(ValueError):
            batch_iterable([1, 2], 0)
