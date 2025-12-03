"""Latency simulation scenarios for realistic slow query testing."""

import asyncio
import random
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from .base import BaseScenario, BenchmarkResult, Timer


class LatencySimulationScenario(BaseScenario):
    """
    Simulates slow queries and high traffic scenarios.

    Key test cases:
    1. Slow queries (simulated DB latency via SLEEP)
    2. High concurrency with slow queries
    3. Mixed fast/slow query workloads
    4. Connection pool exhaustion scenarios
    """

    name: str = "latency"
    description: str = "Latency simulation with slow queries and high concurrency"

    def __init__(
        self,
        slow_query_delays: list[float] | None = None,
        concurrency_levels: list[int] | None = None,
    ):
        super().__init__()
        self.slow_query_delays = slow_query_delays or [0.05, 0.1, 0.2, 0.5, 1.0]  # 50ms to 1s
        self.concurrency_levels = concurrency_levels or [10, 50, 100, 200]

    def get_operations(self) -> list[tuple[str, Callable]]:
        """Return list of (operation_name, operation_function) tuples."""
        return [
            (f"slow_query_{int(d * 1000)}ms", self.slow_query_sync) for d in self.slow_query_delays
        ]

    # ==================== SYNC OPERATIONS ====================

    def slow_query_sync(self, session: Session, delay_seconds: float = 0.1) -> dict:
        """Execute a query with simulated network/DB latency using MySQL SLEEP."""
        result = session.execute(
            text(f"SELECT SLEEP({delay_seconds}), COUNT(*) FROM benchmark_users")
        )
        row = result.fetchone()
        return {"delay": delay_seconds, "count": row[1] if row else 0}

    def complex_slow_query_sync(self, session: Session, delay_seconds: float = 0.1) -> dict:
        """
        Complex query that simulates real-world slow operations:
        - JOIN across tables
        - Aggregation
        - Subqueries
        - Plus simulated latency
        """
        # Simulate slow query with actual work + sleep
        query = text(f"""
            SELECT
                SLEEP({delay_seconds / 2}),
                u.status,
                COUNT(DISTINCT u.id) as user_count,
                COUNT(p.id) as post_count,
                AVG(u.score) as avg_score
            FROM benchmark_users u
            LEFT JOIN benchmark_posts p ON u.id = p.user_id
            GROUP BY u.status
            ORDER BY user_count DESC
        """)
        result = session.execute(query)
        rows = result.fetchall()

        # Additional sleep to simulate network latency
        session.execute(text(f"SELECT SLEEP({delay_seconds / 2})"))

        return {
            "delay": delay_seconds,
            "status_count": len(rows),
            "data": [dict(row._mapping) for row in rows] if rows else [],
        }

    def mixed_workload_sync(
        self, session: Session, fast_ratio: float = 0.7, slow_delay: float = 0.1
    ) -> dict:
        """Mixed workload with fast and slow queries."""
        results = []

        for _ in range(10):
            if random.random() < fast_ratio:
                # Fast query
                result = session.execute(text("SELECT 1"))
                result.fetchone()
                results.append(("fast", 0))
            else:
                # Slow query
                result = session.execute(text(f"SELECT SLEEP({slow_delay}), 1"))
                result.fetchone()
                results.append(("slow", slow_delay))

        return {
            "operations": len(results),
            "fast_count": sum(1 for r in results if r[0] == "fast"),
            "slow_count": sum(1 for r in results if r[0] == "slow"),
        }

    # ==================== ASYNC OPERATIONS ====================

    async def slow_query_async(self, session: AsyncSession, delay_seconds: float = 0.1) -> dict:
        """Execute a query with simulated network/DB latency using MySQL SLEEP."""
        result = await session.execute(
            text(f"SELECT SLEEP({delay_seconds}), COUNT(*) FROM benchmark_users")
        )
        row = result.fetchone()
        return {"delay": delay_seconds, "count": row[1] if row else 0}

    async def complex_slow_query_async(
        self, session: AsyncSession, delay_seconds: float = 0.1
    ) -> dict:
        """Complex query with simulated latency - async version."""
        query = text(f"""
            SELECT
                SLEEP({delay_seconds / 2}),
                u.status,
                COUNT(DISTINCT u.id) as user_count,
                COUNT(p.id) as post_count,
                AVG(u.score) as avg_score
            FROM benchmark_users u
            LEFT JOIN benchmark_posts p ON u.id = p.user_id
            GROUP BY u.status
            ORDER BY user_count DESC
        """)
        result = await session.execute(query)
        rows = result.fetchall()

        await session.execute(text(f"SELECT SLEEP({delay_seconds / 2})"))

        return {
            "delay": delay_seconds,
            "status_count": len(rows),
            "data": [dict(row._mapping) for row in rows] if rows else [],
        }

    async def mixed_workload_async(
        self, session: AsyncSession, fast_ratio: float = 0.7, slow_delay: float = 0.1
    ) -> dict:
        """Mixed workload with fast and slow queries - async version."""
        results = []

        for _ in range(10):
            if random.random() < fast_ratio:
                result = await session.execute(text("SELECT 1"))
                result.fetchone()
                results.append(("fast", 0))
            else:
                result = await session.execute(text(f"SELECT SLEEP({slow_delay}), 1"))
                result.fetchone()
                results.append(("slow", slow_delay))

        return {
            "operations": len(results),
            "fast_count": sum(1 for r in results if r[0] == "fast"),
            "slow_count": sum(1 for r in results if r[0] == "slow"),
        }

    # ==================== CONCURRENT EXECUTION ====================

    def run_concurrent_slow_sync(
        self,
        session_maker,
        delay_seconds: float,
        concurrency: int,
        iterations_per_worker: int,
        executor_pool_size: int = 10,
    ) -> BenchmarkResult:
        """
        Run slow queries concurrently using thread pool.

        This tests how sync driver + executor handles slow queries under load.
        Key insight: Thread pool size limits actual concurrency.
        """
        times: list[float] = []
        errors = 0
        executor = ThreadPoolExecutor(max_workers=executor_pool_size)

        def worker(worker_id: int) -> list[float]:
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    with Timer() as t:
                        session = session_maker()
                        try:
                            self.slow_query_sync(session, delay_seconds)
                            session.commit()
                        finally:
                            session.close()
                    worker_times.append(t.elapsed_ms)
                except Exception:
                    worker_times.append(-1)
            return worker_times

        start_time = time.perf_counter()

        # Submit all workers
        futures = [executor.submit(worker, i) for i in range(concurrency)]

        # Collect results
        for future in futures:
            worker_times = future.result()
            for t in worker_times:
                if t >= 0:
                    times.append(t)
                else:
                    errors += 1

        total_time = time.perf_counter() - start_time
        executor.shutdown(wait=False)

        return BenchmarkResult(
            scenario="latency",
            operation=f"slow_query_{int(delay_seconds * 1000)}ms_c{concurrency}_pool{executor_pool_size}",
            driver="",
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "delay_seconds": delay_seconds,
                "executor_pool_size": executor_pool_size,
                "total_time_seconds": total_time,
            },
        )

    async def run_concurrent_slow_async(
        self,
        session_maker,
        delay_seconds: float,
        concurrency: int,
        iterations_per_worker: int,
    ) -> BenchmarkResult:
        """
        Run slow queries concurrently using native async.

        This tests how native async handles slow queries under load.
        Key insight: No thread pool limit, true concurrent I/O.
        """
        times: list[float] = []
        errors = 0

        async def worker(worker_id: int) -> list[float]:
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    with Timer() as t:
                        async with session_maker() as session:
                            await self.slow_query_async(session, delay_seconds)
                            await session.commit()
                    worker_times.append(t.elapsed_ms)
                except Exception:
                    worker_times.append(-1)
            return worker_times

        start_time = time.perf_counter()

        # Run all workers concurrently
        results = await asyncio.gather(*[worker(i) for i in range(concurrency)])

        for worker_times in results:
            for t in worker_times:
                if t >= 0:
                    times.append(t)
                else:
                    errors += 1

        total_time = time.perf_counter() - start_time

        return BenchmarkResult(
            scenario="latency",
            operation=f"slow_query_{int(delay_seconds * 1000)}ms_c{concurrency}",
            driver="",
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "delay_seconds": delay_seconds,
                "total_time_seconds": total_time,
            },
        )

    async def run_sync_slow_in_executor(
        self,
        session_maker,
        delay_seconds: float,
        concurrency: int,
        iterations_per_worker: int,
        executor_pool_size: int = 10,
    ) -> BenchmarkResult:
        """
        Run slow sync queries in executor from async context.

        This is the key test for mysqlclient + run_in_executor pattern.
        """
        times: list[float] = []
        errors = 0
        executor = ThreadPoolExecutor(max_workers=executor_pool_size)
        loop = asyncio.get_event_loop()

        def sync_slow_query() -> float:
            with Timer() as t:
                session = session_maker()
                try:
                    self.slow_query_sync(session, delay_seconds)
                    session.commit()
                finally:
                    session.close()
            return t.elapsed_ms

        async def worker(worker_id: int) -> list[float]:
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    elapsed = await loop.run_in_executor(executor, sync_slow_query)
                    worker_times.append(elapsed)
                except Exception:
                    worker_times.append(-1)
            return worker_times

        start_time = time.perf_counter()

        results = await asyncio.gather(*[worker(i) for i in range(concurrency)])

        for worker_times in results:
            for t in worker_times:
                if t >= 0:
                    times.append(t)
                else:
                    errors += 1

        total_time = time.perf_counter() - start_time
        executor.shutdown(wait=False)

        return BenchmarkResult(
            scenario="latency",
            operation=f"slow_query_{int(delay_seconds * 1000)}ms_c{concurrency}_pool{executor_pool_size}",
            driver="",
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "delay_seconds": delay_seconds,
                "executor_pool_size": executor_pool_size,
                "total_time_seconds": total_time,
            },
        )

    # ==================== POOL EXHAUSTION TEST ====================

    async def test_pool_exhaustion_executor(
        self,
        session_maker,
        delay_seconds: float,
        concurrency: int,
        executor_pool_size: int,
    ) -> BenchmarkResult:
        """
        Test what happens when concurrent requests exceed executor pool size.

        This demonstrates the key limitation of run_in_executor:
        - If pool_size < concurrency, requests queue up
        - Total time = (concurrency / pool_size) * delay_seconds
        """
        times: list[float] = []
        errors = 0
        executor = ThreadPoolExecutor(max_workers=executor_pool_size)
        loop = asyncio.get_event_loop()

        def sync_slow_query() -> float:
            with Timer() as t:
                session = session_maker()
                try:
                    self.slow_query_sync(session, delay_seconds)
                    session.commit()
                finally:
                    session.close()
            return t.elapsed_ms

        async def single_request() -> float:
            try:
                return await loop.run_in_executor(executor, sync_slow_query)
            except Exception:
                return -1

        start_time = time.perf_counter()

        # Fire all requests at once
        results = await asyncio.gather(*[single_request() for _ in range(concurrency)])

        total_time = time.perf_counter() - start_time

        for t in results:
            if t >= 0:
                times.append(t)
            else:
                errors += 1

        executor.shutdown(wait=False)

        return BenchmarkResult(
            scenario="latency",
            operation=f"pool_exhaustion_{int(delay_seconds * 1000)}ms_c{concurrency}_pool{executor_pool_size}",
            driver="",
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "delay_seconds": delay_seconds,
                "executor_pool_size": executor_pool_size,
                "total_time_seconds": total_time,
                "theoretical_min_time": delay_seconds * (concurrency / executor_pool_size),
            },
        )

    async def test_pool_exhaustion_async(
        self,
        session_maker,
        delay_seconds: float,
        concurrency: int,
    ) -> BenchmarkResult:
        """
        Test native async with same high concurrency.

        Async should handle this better as it's not limited by thread pool.
        """
        times: list[float] = []
        errors = 0

        async def single_request() -> float:
            try:
                with Timer() as t:
                    async with session_maker() as session:
                        await self.slow_query_async(session, delay_seconds)
                        await session.commit()
                return t.elapsed_ms
            except Exception:
                return -1

        start_time = time.perf_counter()

        results = await asyncio.gather(*[single_request() for _ in range(concurrency)])

        total_time = time.perf_counter() - start_time

        for t in results:
            if t >= 0:
                times.append(t)
            else:
                errors += 1

        return BenchmarkResult(
            scenario="latency",
            operation=f"pool_exhaustion_{int(delay_seconds * 1000)}ms_c{concurrency}",
            driver="",
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "delay_seconds": delay_seconds,
                "total_time_seconds": total_time,
                "theoretical_min_time": delay_seconds,  # All should run in parallel
            },
        )

    def get_sync_operations(self) -> list[tuple[str, Callable, dict]]:
        """Get sync operations for benchmarking."""
        operations = []
        for delay in self.slow_query_delays:
            operations.append(
                (
                    f"slow_query_{int(delay * 1000)}ms",
                    self.slow_query_sync,
                    {"delay_seconds": delay},
                )
            )
        return operations

    def get_async_operations(self) -> list[tuple[str, Callable, dict]]:
        """Get async operations for benchmarking."""
        operations = []
        for delay in self.slow_query_delays:
            operations.append(
                (
                    f"slow_query_{int(delay * 1000)}ms",
                    self.slow_query_async,
                    {"delay_seconds": delay},
                )
            )
        return operations
