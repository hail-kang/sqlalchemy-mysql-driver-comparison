"""Realistic workload benchmark scenarios."""

import asyncio
import random
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..models import BenchmarkEvent, BenchmarkUser
from .base import BaseScenario, BenchmarkResult, Timer
from .transaction import generate_event_data, generate_user_data


class WorkloadScenario(BaseScenario):
    """
    Realistic workload simulation benchmarks.

    Simulates real application patterns:
    - Read-heavy (80% reads, 20% writes)
    - Write-heavy (20% reads, 80% writes)
    - Balanced (50% reads, 50% writes)
    """

    name = "workload"
    description = "Realistic workload simulation tests"

    def __init__(
        self,
        workload_mixes: list[tuple[float, float]] | None = None,
        operations_per_test: int = 1000,
    ):
        super().__init__()
        # (read_ratio, write_ratio)
        self.workload_mixes = workload_mixes or [(0.8, 0.2), (0.5, 0.5), (0.2, 0.8)]
        self.operations_per_test = operations_per_test

    # ==================== READ OPERATIONS ====================

    def read_user_by_id(self, session: Session, user_id: int | None = None) -> Any:
        """Read a user by ID."""
        if user_id is None:
            user_id = random.randint(1, 1000)
        stmt = select(BenchmarkUser).where(BenchmarkUser.id == user_id)
        result = session.execute(stmt)
        return result.scalar_one_or_none()

    def read_users_list(self, session: Session, limit: int = 20) -> list:
        """Read a list of users."""
        offset = random.randint(0, 100)
        stmt = select(BenchmarkUser).offset(offset).limit(limit)
        result = session.execute(stmt)
        return list(result.scalars().all())

    def read_user_stats(self, session: Session) -> dict:
        """Read aggregated user stats."""
        result = session.execute(
            text("""
                SELECT
                    status,
                    COUNT(*) as count,
                    AVG(score) as avg_score
                FROM benchmark_users
                GROUP BY status
            """)
        )
        return [dict(row._mapping) for row in result.fetchall()]

    async def read_user_by_id_async(self, session: AsyncSession, user_id: int | None = None) -> Any:
        """Read a user by ID (async)."""
        if user_id is None:
            user_id = random.randint(1, 1000)
        stmt = select(BenchmarkUser).where(BenchmarkUser.id == user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    async def read_users_list_async(self, session: AsyncSession, limit: int = 20) -> list:
        """Read a list of users (async)."""
        offset = random.randint(0, 100)
        stmt = select(BenchmarkUser).offset(offset).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def read_user_stats_async(self, session: AsyncSession) -> dict:
        """Read aggregated user stats (async)."""
        result = await session.execute(
            text("""
                SELECT
                    status,
                    COUNT(*) as count,
                    AVG(score) as avg_score
                FROM benchmark_users
                GROUP BY status
            """)
        )
        return [dict(row._mapping) for row in result.fetchall()]

    # ==================== WRITE OPERATIONS ====================

    def write_create_user(self, session: Session) -> BenchmarkUser:
        """Create a new user."""
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        session.flush()
        return user

    def write_update_score(self, session: Session, user_id: int | None = None) -> int:
        """Update a user's score."""
        if user_id is None:
            user_id = random.randint(1, 1000)
        delta = random.randint(-10, 50)
        stmt = (
            update(BenchmarkUser)
            .where(BenchmarkUser.id == user_id)
            .values(score=BenchmarkUser.score + delta)
        )
        result = session.execute(stmt)
        session.flush()
        return result.rowcount

    def write_log_event(self, session: Session) -> BenchmarkEvent:
        """Log an event."""
        event = BenchmarkEvent(**generate_event_data())
        session.add(event)
        session.flush()
        return event

    async def write_create_user_async(self, session: AsyncSession) -> BenchmarkUser:
        """Create a new user (async)."""
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        await session.flush()
        return user

    async def write_update_score_async(
        self, session: AsyncSession, user_id: int | None = None
    ) -> int:
        """Update a user's score (async)."""
        if user_id is None:
            user_id = random.randint(1, 1000)
        delta = random.randint(-10, 50)
        stmt = (
            update(BenchmarkUser)
            .where(BenchmarkUser.id == user_id)
            .values(score=BenchmarkUser.score + delta)
        )
        result = await session.execute(stmt)
        await session.flush()
        return result.rowcount

    async def write_log_event_async(self, session: AsyncSession) -> BenchmarkEvent:
        """Log an event (async)."""
        event = BenchmarkEvent(**generate_event_data())
        session.add(event)
        await session.flush()
        return event

    # ==================== WORKLOAD EXECUTION ====================

    def _get_random_read_op_sync(self) -> Callable:
        """Get a random read operation."""
        ops = [self.read_user_by_id, self.read_users_list, self.read_user_stats]
        return random.choice(ops)

    def _get_random_write_op_sync(self) -> Callable:
        """Get a random write operation."""
        ops = [self.write_create_user, self.write_update_score, self.write_log_event]
        return random.choice(ops)

    def _get_random_read_op_async(self) -> Callable:
        """Get a random read operation (async)."""
        ops = [self.read_user_by_id_async, self.read_users_list_async, self.read_user_stats_async]
        return random.choice(ops)

    def _get_random_write_op_async(self) -> Callable:
        """Get a random write operation (async)."""
        ops = [
            self.write_create_user_async,
            self.write_update_score_async,
            self.write_log_event_async,
        ]
        return random.choice(ops)

    def run_workload_sync(
        self,
        session_maker,
        read_ratio: float,
        write_ratio: float,
        total_operations: int,
    ) -> BenchmarkResult:
        """
        Run mixed workload with specified read/write ratio (sync).
        """
        times: list[float] = []
        errors = 0
        read_count = 0
        write_count = 0

        for _ in range(total_operations):
            is_read = random.random() < read_ratio

            try:
                session = session_maker()
                try:
                    with Timer() as t:
                        if is_read:
                            op = self._get_random_read_op_sync()
                            op(session)
                            read_count += 1
                        else:
                            op = self._get_random_write_op_sync()
                            op(session)
                            write_count += 1
                        session.commit()
                    times.append(t.elapsed_ms)
                finally:
                    session.close()
            except Exception:
                errors += 1

        return BenchmarkResult(
            scenario=self.name,
            operation=f"workload_{int(read_ratio * 100)}r_{int(write_ratio * 100)}w",
            driver="sync",
            concurrency=1,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "read_ratio": read_ratio,
                "write_ratio": write_ratio,
                "read_count": read_count,
                "write_count": write_count,
            },
        )

    async def run_workload_async(
        self,
        session_maker,
        read_ratio: float,
        write_ratio: float,
        total_operations: int,
    ) -> BenchmarkResult:
        """
        Run mixed workload with specified read/write ratio (async).
        """
        times: list[float] = []
        errors = 0
        read_count = 0
        write_count = 0

        for _ in range(total_operations):
            is_read = random.random() < read_ratio

            try:
                async with session_maker() as session:
                    with Timer() as t:
                        if is_read:
                            op = self._get_random_read_op_async()
                            await op(session)
                            read_count += 1
                        else:
                            op = self._get_random_write_op_async()
                            await op(session)
                            write_count += 1
                        await session.commit()
                    times.append(t.elapsed_ms)
            except Exception:
                errors += 1

        return BenchmarkResult(
            scenario=self.name,
            operation=f"workload_{int(read_ratio * 100)}r_{int(write_ratio * 100)}w",
            driver="async",
            concurrency=1,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "read_ratio": read_ratio,
                "write_ratio": write_ratio,
                "read_count": read_count,
                "write_count": write_count,
            },
        )

    async def run_workload_sync_in_executor(
        self,
        session_maker,
        read_ratio: float,
        write_ratio: float,
        total_operations: int,
        executor_pool_size: int = 10,
    ) -> BenchmarkResult:
        """
        Run mixed workload using sync driver via executor (async context).

        Key test for mysqlclient + run_in_executor performance.
        """
        times: list[float] = []
        errors = 0
        read_count = 0
        write_count = 0

        executor = ThreadPoolExecutor(max_workers=executor_pool_size)
        loop = asyncio.get_event_loop()

        def sync_operation(is_read: bool) -> tuple[float, bool]:
            """Execute sync operation and return (time, is_read)."""
            with Timer() as t:
                session = session_maker()
                try:
                    if is_read:
                        op = self._get_random_read_op_sync()
                        op(session)
                    else:
                        op = self._get_random_write_op_sync()
                        op(session)
                    session.commit()
                finally:
                    session.close()
            return t.elapsed_ms, is_read

        for _ in range(total_operations):
            is_read = random.random() < read_ratio

            try:
                elapsed, was_read = await loop.run_in_executor(executor, sync_operation, is_read)
                times.append(elapsed)
                if was_read:
                    read_count += 1
                else:
                    write_count += 1
            except Exception:
                errors += 1

        executor.shutdown(wait=False)

        return BenchmarkResult(
            scenario=self.name,
            operation=f"workload_{int(read_ratio * 100)}r_{int(write_ratio * 100)}w_executor",
            driver="sync_executor",
            concurrency=1,
            iterations=len(times),
            times_ms=times,
            errors=errors,
            params={
                "read_ratio": read_ratio,
                "write_ratio": write_ratio,
                "read_count": read_count,
                "write_count": write_count,
                "executor_pool_size": executor_pool_size,
            },
        )

    # ==================== CONCURRENT WORKLOAD ====================

    def run_concurrent_workload_sync(
        self,
        session_maker,
        read_ratio: float,
        write_ratio: float,
        concurrency: int,
        operations_per_worker: int,
    ) -> BenchmarkResult:
        """Run concurrent mixed workload (sync with threads)."""
        all_times: list[float] = []
        total_reads = 0
        total_writes = 0
        errors = 0

        def worker() -> tuple[list[float], int, int, int]:
            worker_times = []
            reads = writes = errs = 0

            for _ in range(operations_per_worker):
                is_read = random.random() < read_ratio
                try:
                    session = session_maker()
                    try:
                        with Timer() as t:
                            if is_read:
                                op = self._get_random_read_op_sync()
                                op(session)
                                reads += 1
                            else:
                                op = self._get_random_write_op_sync()
                                op(session)
                                writes += 1
                            session.commit()
                        worker_times.append(t.elapsed_ms)
                    finally:
                        session.close()
                except Exception:
                    errs += 1

            return worker_times, reads, writes, errs

        start_time = time.perf_counter()

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [executor.submit(worker) for _ in range(concurrency)]
            for future in futures:
                times, reads, writes, errs = future.result()
                all_times.extend(times)
                total_reads += reads
                total_writes += writes
                errors += errs

        total_time = (time.perf_counter() - start_time) * 1000

        return BenchmarkResult(
            scenario=self.name,
            operation=f"concurrent_workload_{int(read_ratio * 100)}r_{int(write_ratio * 100)}w",
            driver="sync",
            concurrency=concurrency,
            iterations=len(all_times),
            times_ms=all_times,
            errors=errors,
            params={
                "read_ratio": read_ratio,
                "write_ratio": write_ratio,
                "concurrency": concurrency,
                "operations_per_worker": operations_per_worker,
                "read_count": total_reads,
                "write_count": total_writes,
                "total_time_ms": total_time,
            },
        )

    async def run_concurrent_workload_async(
        self,
        session_maker,
        read_ratio: float,
        write_ratio: float,
        concurrency: int,
        operations_per_worker: int,
    ) -> BenchmarkResult:
        """Run concurrent mixed workload (native async)."""
        all_times: list[float] = []
        total_reads = 0
        total_writes = 0
        errors = 0

        async def worker() -> tuple[list[float], int, int, int]:
            worker_times = []
            reads = writes = errs = 0

            for _ in range(operations_per_worker):
                is_read = random.random() < read_ratio
                try:
                    async with session_maker() as session:
                        with Timer() as t:
                            if is_read:
                                op = self._get_random_read_op_async()
                                await op(session)
                                reads += 1
                            else:
                                op = self._get_random_write_op_async()
                                await op(session)
                                writes += 1
                            await session.commit()
                        worker_times.append(t.elapsed_ms)
                except Exception:
                    errs += 1

            return worker_times, reads, writes, errs

        start_time = time.perf_counter()

        results = await asyncio.gather(*[worker() for _ in range(concurrency)])

        for times, reads, writes, errs in results:
            all_times.extend(times)
            total_reads += reads
            total_writes += writes
            errors += errs

        total_time = (time.perf_counter() - start_time) * 1000

        return BenchmarkResult(
            scenario=self.name,
            operation=f"concurrent_workload_{int(read_ratio * 100)}r_{int(write_ratio * 100)}w",
            driver="async",
            concurrency=concurrency,
            iterations=len(all_times),
            times_ms=all_times,
            errors=errors,
            params={
                "read_ratio": read_ratio,
                "write_ratio": write_ratio,
                "concurrency": concurrency,
                "operations_per_worker": operations_per_worker,
                "read_count": total_reads,
                "write_count": total_writes,
                "total_time_ms": total_time,
            },
        )

    def get_operations(self) -> list[tuple[str, Callable]]:
        """Return base operations (used by base class)."""
        return [
            ("read_user_by_id", self.read_user_by_id),
            ("read_users_list", self.read_users_list),
            ("write_create_user", self.write_create_user),
            ("write_update_score", self.write_update_score),
        ]
