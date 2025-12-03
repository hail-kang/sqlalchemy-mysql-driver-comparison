"""Asynchronous benchmark runner for aiomysql, asyncmy, and sync drivers via executor."""

import asyncio

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from ..config import BenchmarkConfig, DatabaseConfig, DriverType
from ..database import DatabaseFactory
from ..models import create_all_tables_async
from ..scenarios.base import BenchmarkResult, Timer
from ..scenarios.concurrent import ConcurrentScenario
from ..scenarios.simple import SimpleQueryScenario
from ..scenarios.transaction import TransactionScenario
from ..scenarios.workload import WorkloadScenario

console = Console()


class AsyncRunner:
    """
    Runner for async MySQL drivers (aiomysql, asyncmy).

    Also supports running sync drivers (mysqlclient, PyMySQL) via run_in_executor
    for comparison purposes.
    """

    def __init__(
        self,
        driver: DriverType,
        db_config: DatabaseConfig | None = None,
        bench_config: BenchmarkConfig | None = None,
        use_executor: bool = False,
    ):
        """
        Initialize async runner.

        Args:
            driver: The MySQL driver to use
            db_config: Database configuration
            bench_config: Benchmark configuration
            use_executor: If True and driver is sync, use run_in_executor
        """
        self.driver = driver
        self.db_config = db_config or DatabaseConfig.from_env()
        self.bench_config = bench_config or BenchmarkConfig()
        self.factory = DatabaseFactory(self.db_config)
        self.results: list[BenchmarkResult] = []
        self.use_executor = use_executor

        # Validate configuration
        if not driver.is_async and not use_executor:
            raise ValueError(
                f"{driver} is a sync driver. Set use_executor=True to run via executor."
            )

    async def setup(self) -> None:
        """Setup database tables."""
        if self.driver.is_async:
            engine = self.factory.get_async_engine(self.driver)
            await create_all_tables_async(engine)
        else:
            # For sync driver with executor, setup sync
            from ..models import create_all_tables

            engine = self.factory.get_sync_engine(self.driver)
            create_all_tables(engine)

        console.print(f"[green]Tables created for {self.driver.value}[/green]")

    def verify_connection(self) -> bool:
        """Verify database connection (sync context)."""
        return self.factory.verify_connection(self.driver)

    async def verify_connection_async(self) -> bool:
        """Verify database connection (async context)."""
        return await self.factory.verify_connection_async(self.driver)

    async def run_simple_scenario(self) -> list[BenchmarkResult]:
        """Run simple query benchmarks."""
        scenario = SimpleQueryScenario(row_counts=self.bench_config.row_counts)
        results = []

        driver_label = f"{self.driver.value}_executor" if self.use_executor else self.driver.value

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            if self.driver.is_async:
                operations = scenario.get_async_operations()
            else:
                operations = scenario.get_sync_operations()

            task = progress.add_task(
                f"[cyan]Running simple queries ({driver_label})...",
                total=len(operations),
            )

            for op_name, op_func, op_kwargs in operations:
                times = []
                errors = 0

                if self.driver.is_async:
                    # Native async execution
                    session_maker = self.factory.get_async_session_maker(self.driver)

                    # Warmup
                    for _ in range(self.bench_config.warmup_iterations):
                        try:
                            async with session_maker() as session:
                                await op_func(session, **op_kwargs)
                        except Exception:
                            pass

                    # Benchmark
                    for _ in range(self.bench_config.benchmark_iterations):
                        try:
                            with Timer() as t:
                                async with session_maker() as session:
                                    await op_func(session, **op_kwargs)
                            times.append(t.elapsed_ms)
                        except Exception:
                            errors += 1

                else:
                    # Sync driver via executor
                    session_maker = self.factory.get_sync_session_maker(self.driver)
                    loop = asyncio.get_event_loop()
                    executor = self.factory.get_executor(self.bench_config.executor_pool_size)

                    def sync_op():
                        with Timer() as t:
                            session = session_maker()
                            try:
                                op_func(session, **op_kwargs)
                                session.commit()
                            finally:
                                session.close()
                        return t.elapsed_ms

                    # Warmup
                    for _ in range(self.bench_config.warmup_iterations):
                        try:
                            await loop.run_in_executor(executor, sync_op)
                        except Exception:
                            pass

                    # Benchmark
                    for _ in range(self.bench_config.benchmark_iterations):
                        try:
                            elapsed = await loop.run_in_executor(executor, sync_op)
                            times.append(elapsed)
                        except Exception:
                            errors += 1

                result = BenchmarkResult(
                    scenario="simple",
                    operation=op_name,
                    driver=driver_label,
                    concurrency=1,
                    iterations=len(times),
                    times_ms=times,
                    errors=errors,
                    params=op_kwargs,
                )
                results.append(result)
                progress.advance(task)

        self.results.extend(results)
        return results

    async def run_transaction_scenario(self) -> list[BenchmarkResult]:
        """Run transaction benchmarks."""
        scenario = TransactionScenario(batch_sizes=self.bench_config.batch_sizes)
        results = []

        driver_label = f"{self.driver.value}_executor" if self.use_executor else self.driver.value

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            if self.driver.is_async:
                operations = scenario.get_async_operations()
            else:
                operations = scenario.get_sync_operations()

            task = progress.add_task(
                f"[cyan]Running transactions ({driver_label})...",
                total=len(operations),
            )

            for op_name, op_func, op_kwargs in operations:
                times = []
                errors = 0
                iterations = min(self.bench_config.benchmark_iterations, 50)

                if self.driver.is_async:
                    session_maker = self.factory.get_async_session_maker(self.driver)

                    # Warmup
                    for _ in range(self.bench_config.warmup_iterations):
                        try:
                            async with session_maker() as session:
                                await op_func(session, **op_kwargs)
                                await session.commit()
                        except Exception:
                            pass

                    # Benchmark
                    for _ in range(iterations):
                        try:
                            with Timer() as t:
                                async with session_maker() as session:
                                    await op_func(session, **op_kwargs)
                                    await session.commit()
                            times.append(t.elapsed_ms)
                        except Exception:
                            errors += 1

                else:
                    session_maker = self.factory.get_sync_session_maker(self.driver)
                    loop = asyncio.get_event_loop()
                    executor = self.factory.get_executor(self.bench_config.executor_pool_size)

                    def sync_op():
                        with Timer() as t:
                            session = session_maker()
                            try:
                                op_func(session, **op_kwargs)
                                session.commit()
                            finally:
                                session.close()
                        return t.elapsed_ms

                    # Warmup
                    for _ in range(self.bench_config.warmup_iterations):
                        try:
                            await loop.run_in_executor(executor, sync_op)
                        except Exception:
                            pass

                    # Benchmark
                    for _ in range(iterations):
                        try:
                            elapsed = await loop.run_in_executor(executor, sync_op)
                            times.append(elapsed)
                        except Exception:
                            errors += 1

                result = BenchmarkResult(
                    scenario="transaction",
                    operation=op_name,
                    driver=driver_label,
                    concurrency=1,
                    iterations=len(times),
                    times_ms=times,
                    errors=errors,
                    params=op_kwargs,
                )
                results.append(result)
                progress.advance(task)

        self.results.extend(results)
        return results

    async def run_concurrent_scenario(self) -> list[BenchmarkResult]:
        """Run concurrent query benchmarks."""
        scenario = ConcurrentScenario(concurrency_levels=self.bench_config.concurrency_levels)
        results = []

        driver_label = f"{self.driver.value}_executor" if self.use_executor else self.driver.value

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            if self.driver.is_async:
                operations = scenario.get_async_operations()
            else:
                operations = scenario.get_operations()

            total_tests = len(operations) * len(self.bench_config.concurrency_levels)
            task = progress.add_task(
                f"[cyan]Running concurrent tests ({driver_label})...",
                total=total_tests,
            )

            for op_name, op_func in operations:
                for concurrency in self.bench_config.concurrency_levels:
                    iterations_per_worker = max(
                        10, self.bench_config.benchmark_iterations // concurrency
                    )

                    if self.driver.is_async:
                        session_maker = self.factory.get_async_session_maker(self.driver)
                        result = await scenario.run_concurrent_async(
                            session_maker=session_maker,
                            query_func=op_func,
                            concurrency=concurrency,
                            iterations_per_worker=iterations_per_worker,
                        )
                    else:
                        session_maker = self.factory.get_sync_session_maker(self.driver)
                        # Get the sync version of the operation
                        sync_op = getattr(scenario, op_name, None)
                        if sync_op is None:
                            sync_op = op_func

                        result = await scenario.run_sync_in_executor(
                            session_maker=session_maker,
                            query_func=sync_op,
                            concurrency=concurrency,
                            iterations_per_worker=iterations_per_worker,
                            executor_pool_size=self.bench_config.executor_pool_size,
                        )

                    result.driver = driver_label
                    result.operation = f"{op_name}_c{concurrency}"
                    results.append(result)
                    progress.advance(task)

        self.results.extend(results)
        return results

    async def run_workload_scenario(self) -> list[BenchmarkResult]:
        """Run realistic workload benchmarks."""
        scenario = WorkloadScenario(
            workload_mixes=self.bench_config.workload_mixes,
            operations_per_test=min(self.bench_config.benchmark_iterations * 5, 500),
        )
        results = []

        driver_label = f"{self.driver.value}_executor" if self.use_executor else self.driver.value

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            total_tests = len(self.bench_config.workload_mixes) * 2
            task = progress.add_task(
                f"[cyan]Running workload tests ({driver_label})...",
                total=total_tests,
            )

            for read_ratio, write_ratio in self.bench_config.workload_mixes:
                if self.driver.is_async:
                    session_maker = self.factory.get_async_session_maker(self.driver)

                    # Single-threaded workload
                    result = await scenario.run_workload_async(
                        session_maker=session_maker,
                        read_ratio=read_ratio,
                        write_ratio=write_ratio,
                        total_operations=scenario.operations_per_test,
                    )
                    result.driver = driver_label
                    results.append(result)
                    progress.advance(task)

                    # Concurrent workload
                    for concurrency in [10, 50]:
                        if concurrency in self.bench_config.concurrency_levels:
                            result = await scenario.run_concurrent_workload_async(
                                session_maker=session_maker,
                                read_ratio=read_ratio,
                                write_ratio=write_ratio,
                                concurrency=concurrency,
                                operations_per_worker=50,
                            )
                            result.driver = driver_label
                            results.append(result)
                    progress.advance(task)

                else:
                    session_maker = self.factory.get_sync_session_maker(self.driver)

                    # Single-threaded via executor
                    result = await scenario.run_workload_sync_in_executor(
                        session_maker=session_maker,
                        read_ratio=read_ratio,
                        write_ratio=write_ratio,
                        total_operations=scenario.operations_per_test,
                        executor_pool_size=self.bench_config.executor_pool_size,
                    )
                    result.driver = driver_label
                    results.append(result)
                    progress.advance(task)

                    # Note: Concurrent workload with executor is complex
                    # Using the sync concurrent for comparison
                    progress.advance(task)

        self.results.extend(results)
        return results

    async def run_all(self) -> list[BenchmarkResult]:
        """Run all benchmark scenarios."""
        driver_label = f"{self.driver.value}_executor" if self.use_executor else self.driver.value
        console.print(f"\n[bold blue]Running benchmarks for {driver_label}[/bold blue]\n")

        await self.setup()

        await self.run_simple_scenario()
        await self.run_transaction_scenario()
        await self.run_concurrent_scenario()
        await self.run_workload_scenario()

        console.print(
            f"\n[green]Completed {len(self.results)} benchmark tests for {driver_label}[/green]"
        )

        return self.results

    async def cleanup(self) -> None:
        """Cleanup resources."""
        await self.factory.close_all()
