"""Concurrent query benchmark scenarios."""

import asyncio
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..models import BenchmarkUser
from .base import BaseScenario, BenchmarkResult, Timer


class ConcurrentScenario(BaseScenario):
    """
    Concurrent connection benchmarks.

    Tests how drivers handle multiple simultaneous connections.
    This is critical for comparing mysqlclient + run_in_executor vs native async.
    """

    name = "concurrent"
    description = "Concurrent connection and query performance tests"

    def __init__(self, concurrency_levels: list[int] | None = None):
        super().__init__()
        self.concurrency_levels = concurrency_levels or [1, 10, 50, 100, 200]

    # ==================== QUERY FUNCTIONS ====================

    def query_select_one(self, session: Session) -> int:
        """Simple query for concurrency test."""
        result = session.execute(text("SELECT 1"))
        return result.scalar()

    def query_select_users(self, session: Session, limit: int = 10) -> list:
        """Select users query for concurrency test."""
        stmt = select(BenchmarkUser).limit(limit)
        result = session.execute(stmt)
        return list(result.scalars().all())

    def query_mixed_workload(self, session: Session) -> dict:
        """Mixed read workload."""
        # Simple select
        session.execute(text("SELECT 1"))

        # User query
        stmt = select(BenchmarkUser).limit(10)
        users = session.execute(stmt).scalars().all()

        # Aggregation
        agg = session.execute(text("SELECT COUNT(*), AVG(score) FROM benchmark_users")).fetchone()

        return {"users": len(list(users)), "stats": agg}

    async def query_select_one_async(self, session: AsyncSession) -> int:
        """Simple async query for concurrency test."""
        result = await session.execute(text("SELECT 1"))
        return result.scalar()

    async def query_select_users_async(self, session: AsyncSession, limit: int = 10) -> list:
        """Select users async query for concurrency test."""
        stmt = select(BenchmarkUser).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def query_mixed_workload_async(self, session: AsyncSession) -> dict:
        """Mixed read workload async."""
        # Simple select
        await session.execute(text("SELECT 1"))

        # User query
        stmt = select(BenchmarkUser).limit(10)
        users = (await session.execute(stmt)).scalars().all()

        # Aggregation
        agg = (
            await session.execute(text("SELECT COUNT(*), AVG(score) FROM benchmark_users"))
        ).fetchone()

        return {"users": len(list(users)), "stats": agg}

    # ==================== SYNC CONCURRENT EXECUTION ====================

    def run_concurrent_sync(
        self,
        session_maker,
        query_func: Callable,
        concurrency: int,
        iterations_per_worker: int,
        query_kwargs: dict | None = None,
    ) -> BenchmarkResult:
        """
        Run concurrent sync queries using ThreadPoolExecutor.

        This simulates how mysqlclient would be used in an async context
        via run_in_executor.
        """
        query_kwargs = query_kwargs or {}
        times: list[float] = []
        errors = 0

        def worker(worker_id: int) -> list[float]:
            """Worker function for thread."""
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    with Timer() as t:
                        session = session_maker()
                        try:
                            query_func(session, **query_kwargs)
                            session.commit()
                        finally:
                            session.close()
                    worker_times.append(t.elapsed_ms)
                except Exception:
                    worker_times.append(-1)  # Mark error
            return worker_times

        start_time = time.perf_counter()

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [executor.submit(worker, i) for i in range(concurrency)]

            for future in as_completed(futures):
                worker_times = future.result()
                for t in worker_times:
                    if t >= 0:
                        times.append(t)
                    else:
                        errors += 1

        total_time = (time.perf_counter() - start_time) * 1000

        return BenchmarkResult(
            scenario=self.name,
            operation=query_func.__name__,
            driver="sync",  # Will be set by runner
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "concurrency": concurrency,
                "iterations_per_worker": iterations_per_worker,
                "total_time_ms": total_time,
            },
        )

    # ==================== ASYNC CONCURRENT EXECUTION ====================

    async def run_concurrent_async(
        self,
        session_maker,
        query_func: Callable,
        concurrency: int,
        iterations_per_worker: int,
        query_kwargs: dict | None = None,
    ) -> BenchmarkResult:
        """
        Run concurrent async queries using asyncio.gather.

        This tests native async driver performance.
        """
        query_kwargs = query_kwargs or {}
        times: list[float] = []
        errors = 0

        async def worker(worker_id: int) -> list[float]:
            """Async worker coroutine."""
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    with Timer() as t:
                        async with session_maker() as session:
                            await query_func(session, **query_kwargs)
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

        total_time = (time.perf_counter() - start_time) * 1000

        return BenchmarkResult(
            scenario=self.name,
            operation=query_func.__name__,
            driver="async",  # Will be set by runner
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "concurrency": concurrency,
                "iterations_per_worker": iterations_per_worker,
                "total_time_ms": total_time,
            },
        )

    # ==================== RUN_IN_EXECUTOR TEST ====================

    async def run_sync_in_executor(
        self,
        session_maker,
        query_func: Callable,
        concurrency: int,
        iterations_per_worker: int,
        executor_pool_size: int = 10,
        query_kwargs: dict | None = None,
    ) -> BenchmarkResult:
        """
        Run sync driver queries via run_in_executor.

        THIS IS THE KEY TEST: Does mysqlclient + run_in_executor
        outperform native async drivers?
        """
        query_kwargs = query_kwargs or {}
        times: list[float] = []
        errors = 0

        executor = ThreadPoolExecutor(max_workers=executor_pool_size)
        loop = asyncio.get_event_loop()

        def sync_query() -> float:
            """Execute sync query and return time."""
            with Timer() as t:
                session = session_maker()
                try:
                    query_func(session, **query_kwargs)
                    session.commit()
                finally:
                    session.close()
            return t.elapsed_ms

        async def worker(worker_id: int) -> list[float]:
            """Async worker that uses executor for sync queries."""
            worker_times = []
            for _ in range(iterations_per_worker):
                try:
                    elapsed = await loop.run_in_executor(executor, sync_query)
                    worker_times.append(elapsed)
                except Exception:
                    worker_times.append(-1)
            return worker_times

        start_time = time.perf_counter()

        # Run all workers concurrently (but they use executor internally)
        results = await asyncio.gather(*[worker(i) for i in range(concurrency)])

        for worker_times in results:
            for t in worker_times:
                if t >= 0:
                    times.append(t)
                else:
                    errors += 1

        total_time = (time.perf_counter() - start_time) * 1000
        executor.shutdown(wait=False)

        return BenchmarkResult(
            scenario=self.name,
            operation=f"{query_func.__name__}_executor",
            driver="sync_executor",  # Will be set by runner
            concurrency=concurrency,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "concurrency": concurrency,
                "iterations_per_worker": iterations_per_worker,
                "executor_pool_size": executor_pool_size,
                "total_time_ms": total_time,
            },
        )

    def get_operations(self) -> list[tuple[str, Callable]]:
        """Return operations list."""
        return [
            ("query_select_one", self.query_select_one),
            ("query_select_users", self.query_select_users),
            ("query_mixed_workload", self.query_mixed_workload),
        ]

    def get_async_operations(self) -> list[tuple[str, Callable]]:
        """Return async operations list."""
        return [
            ("query_select_one", self.query_select_one_async),
            ("query_select_users", self.query_select_users_async),
            ("query_mixed_workload", self.query_mixed_workload_async),
        ]
