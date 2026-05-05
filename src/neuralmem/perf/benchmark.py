"""Real benchmark harness for NeuralMem — measures actual latency and throughput.

Usage::

    from neuralmem.perf.benchmark import BenchmarkRunner, BenchmarkConfig
    runner = BenchmarkRunner(BenchmarkConfig(
        memory_count=1000,
        query_count=100,
        dimensions=384,
    ))
    report = runner.run()
    print(report.summary())
"""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np


@dataclass
class BenchmarkConfig:
    """Configuration for a benchmark run."""

    memory_count: int = 1000
    query_count: int = 100
    dimensions: int = 384
    batch_size: int = 10
    warmup_rounds: int = 3
    measure_rounds: int = 10


@dataclass
class LatencyMetrics:
    """Latency statistics from benchmark measurements."""

    p50_ms: float = 0.0
    p95_ms: float = 0.0
    p99_ms: float = 0.0
    min_ms: float = 0.0
    max_ms: float = 0.0
    mean_ms: float = 0.0
    stdev_ms: float = 0.0

    @classmethod
    def from_samples(cls, samples: list[float]) -> "LatencyMetrics":
        if not samples:
            return cls()
        sorted_samples = sorted(samples)
        n = len(sorted_samples)
        return cls(
            p50_ms=sorted_samples[int(n * 0.5)],
            p95_ms=sorted_samples[int(n * 0.95)] if n >= 20 else sorted_samples[-1],
            p99_ms=sorted_samples[int(n * 0.99)] if n >= 100 else sorted_samples[-1],
            min_ms=sorted_samples[0],
            max_ms=sorted_samples[-1],
            mean_ms=statistics.mean(sorted_samples),
            stdev_ms=statistics.stdev(sorted_samples) if n > 1 else 0.0,
        )


@dataclass
class BenchmarkReport:
    """Complete benchmark report."""

    config: BenchmarkConfig
    remember_latency: LatencyMetrics = field(default_factory=LatencyMetrics)
    recall_latency: LatencyMetrics = field(default_factory=LatencyMetrics)
    batch_recall_latency: LatencyMetrics = field(default_factory=LatencyMetrics)
    throughput_qps: float = 0.0
    memory_mb: float = 0.0
    errors: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "config": {
                "memory_count": self.config.memory_count,
                "query_count": self.config.query_count,
                "dimensions": self.config.dimensions,
            },
            "remember_p99_ms": round(self.remember_latency.p99_ms, 2),
            "recall_p99_ms": round(self.recall_latency.p99_ms, 2),
            "batch_recall_p99_ms": round(self.batch_recall_latency.p99_ms, 2),
            "throughput_qps": round(self.throughput_qps, 1),
            "memory_mb": round(self.memory_mb, 2),
            "errors": len(self.errors),
        }


class BenchmarkRunner:
    """Run standardized benchmarks against a NeuralMem instance or mock."""

    def __init__(self, config: BenchmarkConfig | None = None) -> None:
        self.config = config or BenchmarkConfig()
        self._rng = np.random.default_rng(42)

    def _generate_memories(self) -> list[dict[str, Any]]:
        """Generate synthetic memory data."""
        memories = []
        for i in range(self.config.memory_count):
            emb = self._rng.standard_normal(self.config.dimensions).tolist()
            memories.append({
                "id": f"mem_{i:06d}",
                "content": f"Synthetic memory content number {i} with some keywords",
                "embedding": emb,
                "importance": float(self._rng.random()),
                "tags": ["benchmark", f"tag_{i % 10}"],
            })
        return memories

    def _generate_queries(self) -> list[list[float]]:
        """Generate query vectors."""
        return [
            self._rng.standard_normal(self.config.dimensions).tolist()
            for _ in range(self.config.query_count)
        ]

    def run(
        self,
        remember_fn: Callable[[dict[str, Any]], Any] | None = None,
        recall_fn: Callable[[list[float]], Any] | None = None,
        batch_recall_fn: Callable[[list[list[float]]], Any] | None = None,
    ) -> BenchmarkReport:
        """Execute benchmark and return report.

        Parameters
        ----------
        remember_fn : callable
            Function accepting a memory dict and returning any result.
        recall_fn : callable
            Function accepting a query vector list and returning any result.
        batch_recall_fn : callable
            Function accepting a list of query vectors and returning any result.
        """
        report = BenchmarkReport(config=self.config)
        memories = self._generate_memories()
        queries = self._generate_queries()

        # Warmup
        for _ in range(self.config.warmup_rounds):
            if remember_fn:
                try:
                    remember_fn(memories[0])
                except Exception as exc:
                    report.errors.append(f"warmup remember: {exc}")
            if recall_fn:
                try:
                    recall_fn(queries[0])
                except Exception as exc:
                    report.errors.append(f"warmup recall: {exc}")

        # Measure remember
        if remember_fn:
            samples = []
            for mem in memories[: self.config.measure_rounds]:
                t0 = time.perf_counter()
                try:
                    remember_fn(mem)
                except Exception as exc:
                    report.errors.append(f"remember: {exc}")
                samples.append((time.perf_counter() - t0) * 1000)
            report.remember_latency = LatencyMetrics.from_samples(samples)

        # Measure recall
        if recall_fn:
            samples = []
            for q in queries[: self.config.measure_rounds]:
                t0 = time.perf_counter()
                try:
                    recall_fn(q)
                except Exception as exc:
                    report.errors.append(f"recall: {exc}")
                samples.append((time.perf_counter() - t0) * 1000)
            report.recall_latency = LatencyMetrics.from_samples(samples)

        # Measure batch recall
        if batch_recall_fn:
            samples = []
            batch = queries[: self.config.batch_size]
            for _ in range(self.config.measure_rounds):
                t0 = time.perf_counter()
                try:
                    batch_recall_fn(batch)
                except Exception as exc:
                    report.errors.append(f"batch_recall: {exc}")
                samples.append((time.perf_counter() - t0) * 1000)
            report.batch_recall_latency = LatencyMetrics.from_samples(samples)

        # Throughput estimate
        total_ops = self.config.measure_rounds * 3  # remember + recall + batch
        total_time_sec = (
            report.remember_latency.mean_ms
            + report.recall_latency.mean_ms
            + report.batch_recall_latency.mean_ms
        ) / 1000
        if total_time_sec > 0:
            report.throughput_qps = total_ops / total_time_sec

        return report
