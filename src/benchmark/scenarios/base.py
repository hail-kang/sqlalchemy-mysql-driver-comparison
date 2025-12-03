"""Base classes for benchmark scenarios."""

import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class BenchmarkResult:
    """Result of a single benchmark run."""

    scenario: str
    operation: str
    driver: str
    concurrency: int
    iterations: int
    times_ms: list[float] = field(default_factory=list)
    errors: int = 0
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def total_time_ms(self) -> float:
        return sum(self.times_ms)

    @property
    def avg_time_ms(self) -> float:
        return np.mean(self.times_ms) if self.times_ms else 0.0

    @property
    def min_time_ms(self) -> float:
        return np.min(self.times_ms) if self.times_ms else 0.0

    @property
    def max_time_ms(self) -> float:
        return np.max(self.times_ms) if self.times_ms else 0.0

    @property
    def std_time_ms(self) -> float:
        return np.std(self.times_ms) if self.times_ms else 0.0

    @property
    def p50_time_ms(self) -> float:
        return np.percentile(self.times_ms, 50) if self.times_ms else 0.0

    @property
    def p95_time_ms(self) -> float:
        return np.percentile(self.times_ms, 95) if self.times_ms else 0.0

    @property
    def p99_time_ms(self) -> float:
        return np.percentile(self.times_ms, 99) if self.times_ms else 0.0

    @property
    def throughput(self) -> float:
        """Operations per second."""
        if self.total_time_ms == 0:
            return 0.0
        return (self.iterations * 1000) / self.total_time_ms

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for storage."""
        return {
            "scenario": self.scenario,
            "operation": self.operation,
            "driver": self.driver,
            "concurrency": self.concurrency,
            "iterations": self.iterations,
            "total_time_ms": self.total_time_ms,
            "avg_time_ms": self.avg_time_ms,
            "min_time_ms": self.min_time_ms,
            "max_time_ms": self.max_time_ms,
            "std_time_ms": self.std_time_ms,
            "p50_time_ms": self.p50_time_ms,
            "p95_time_ms": self.p95_time_ms,
            "p99_time_ms": self.p99_time_ms,
            "throughput": self.throughput,
            "errors": self.errors,
            "params": self.params,
        }


class Timer:
    """Context manager for timing operations."""

    def __init__(self):
        self.start_time: float = 0
        self.end_time: float = 0
        self.elapsed_ms: float = 0

    def __enter__(self):
        self.start_time = time.perf_counter()
        return self

    def __exit__(self, *args):
        self.end_time = time.perf_counter()
        self.elapsed_ms = (self.end_time - self.start_time) * 1000


class BaseScenario(ABC):
    """Base class for all benchmark scenarios."""

    name: str = "base"
    description: str = "Base scenario"

    def __init__(self):
        self.results: list[BenchmarkResult] = []

    @abstractmethod
    def get_operations(self) -> list[tuple[str, Callable]]:
        """
        Return list of (operation_name, operation_function) tuples.
        Each operation_function should accept a session and return None.
        """
        pass

    def measure_sync(
        self,
        operation: Callable,
        session,
        iterations: int,
        warmup: int = 5,
    ) -> list[float]:
        """Measure sync operation execution times."""
        # Warmup
        for _ in range(warmup):
            operation(session)

        # Benchmark
        times = []
        for _ in range(iterations):
            with Timer() as t:
                operation(session)
            times.append(t.elapsed_ms)

        return times

    async def measure_async(
        self,
        operation: Callable,
        session,
        iterations: int,
        warmup: int = 5,
    ) -> list[float]:
        """Measure async operation execution times."""
        # Warmup
        for _ in range(warmup):
            await operation(session)

        # Benchmark
        times = []
        for _ in range(iterations):
            with Timer() as t:
                await operation(session)
            times.append(t.elapsed_ms)

        return times

    def create_result(
        self,
        operation: str,
        driver: str,
        times: list[float],
        concurrency: int = 1,
        params: dict[str, Any] | None = None,
        errors: int = 0,
    ) -> BenchmarkResult:
        """Create a benchmark result."""
        result = BenchmarkResult(
            scenario=self.name,
            operation=operation,
            driver=driver,
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params=params or {},
        )
        self.results.append(result)
        return result
