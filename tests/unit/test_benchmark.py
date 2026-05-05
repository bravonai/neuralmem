"""Tests for real benchmark harness."""
from __future__ import annotations

import pytest

from neuralmem.perf.benchmark import BenchmarkConfig, BenchmarkRunner, LatencyMetrics


class TestLatencyMetrics:
    def test_from_samples_normal(self):
        samples = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        m = LatencyMetrics.from_samples(samples)
        assert m.min_ms == 10
        assert m.max_ms == 100
        assert m.mean_ms == 55.0
        assert m.p50_ms == 60  # index 5

    def test_from_samples_empty(self):
        m = LatencyMetrics.from_samples([])
        assert m.mean_ms == 0.0

    def test_from_samples_single(self):
        m = LatencyMetrics.from_samples([42.0])
        assert m.mean_ms == 42.0
        assert m.stdev_ms == 0.0

    def test_percentiles_with_many_samples(self):
        samples = list(range(100))
        m = LatencyMetrics.from_samples(samples)
        assert m.p50_ms == 50
        assert m.p95_ms == 95
        assert m.p99_ms == 99


class TestBenchmarkRunner:
    def test_init_default_config(self):
        runner = BenchmarkRunner()
        assert runner.config.memory_count == 1000

    def test_init_custom_config(self):
        config = BenchmarkConfig(memory_count=100, query_count=10)
        runner = BenchmarkRunner(config)
        assert runner.config.memory_count == 100

    def test_generate_memories(self):
        runner = BenchmarkRunner(BenchmarkConfig(memory_count=5, dimensions=10))
        memories = runner._generate_memories()
        assert len(memories) == 5
        assert len(memories[0]["embedding"]) == 10
        assert "mem_000000" in memories[0]["id"]

    def test_generate_queries(self):
        runner = BenchmarkRunner(BenchmarkConfig(query_count=3, dimensions=10))
        queries = runner._generate_queries()
        assert len(queries) == 3
        assert len(queries[0]) == 10

    def test_run_with_mock_functions(self):
        runner = BenchmarkRunner(BenchmarkConfig(
            memory_count=10,
            query_count=5,
            dimensions=8,
            warmup_rounds=1,
            measure_rounds=3,
        ))

        remembered = []
        recalled = []
        batch_recalled = []

        def remember_fn(mem):
            remembered.append(mem["id"])

        def recall_fn(q):
            recalled.append(len(q))

        def batch_recall_fn(batch):
            batch_recalled.append(len(batch))

        report = runner.run(remember_fn, recall_fn, batch_recall_fn)

        assert report.remember_latency.mean_ms > 0
        assert report.recall_latency.mean_ms > 0
        assert report.batch_recall_latency.mean_ms > 0
        assert report.throughput_qps > 0
        assert len(report.errors) == 0

    def test_run_with_errors(self):
        runner = BenchmarkRunner(BenchmarkConfig(
            memory_count=3,
            query_count=2,
            dimensions=4,
            warmup_rounds=0,
            measure_rounds=2,
        ))

        def bad_remember(mem):
            raise RuntimeError("boom")

        report = runner.run(remember_fn=bad_remember)
        assert len(report.errors) > 0
        assert "boom" in report.errors[0]

    def test_report_summary(self):
        runner = BenchmarkRunner(BenchmarkConfig(
            memory_count=10, query_count=5, dimensions=8,
            warmup_rounds=1, measure_rounds=3,
        ))
        report = runner.run(lambda m: None, lambda q: None, lambda b: None)
        summary = report.summary()
        assert summary["config"]["memory_count"] == 10
        assert "remember_p99_ms" in summary
        assert "throughput_qps" in summary
        assert "errors" in summary

    def test_run_without_functions(self):
        runner = BenchmarkRunner(BenchmarkConfig(
            memory_count=5, query_count=2, dimensions=4,
            warmup_rounds=0, measure_rounds=1,
        ))
        report = runner.run()
        assert report.remember_latency.mean_ms == 0.0
        assert report.recall_latency.mean_ms == 0.0
