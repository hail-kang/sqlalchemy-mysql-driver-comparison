"""Synchronous benchmark runner for mysqlclient and PyMySQL."""

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from ..config import BenchmarkConfig, DatabaseConfig, DriverType
from ..database import DatabaseFactory
from ..models import create_all_tables
from ..scenarios.base import BenchmarkResult, Timer
from ..scenarios.concurrent import ConcurrentScenario
from ..scenarios.simple import SimpleQueryScenario
from ..scenarios.transaction import TransactionScenario
from ..scenarios.workload import WorkloadScenario

console = Console()


class SyncRunner:
    """Runner for synchronous MySQL drivers (mysqlclient, PyMySQL)."""

    def __init__(
        self,
        driver: DriverType,
        db_config: DatabaseConfig | None = None,
        bench_config: BenchmarkConfig | None = None,
    ):
        if driver.is_async:
            raise ValueError(f"{driver} is an async driver, use AsyncRunner")

        self.driver = driver
        self.db_config = db_config or DatabaseConfig.from_env()
        self.bench_config = bench_config or BenchmarkConfig()
        self.factory = DatabaseFactory(self.db_config)
        self.results: list[BenchmarkResult] = []

    def setup(self) -> None:
        """Setup database tables."""
        engine = self.factory.get_sync_engine(self.driver)
        create_all_tables(engine)
        console.print(f"[green]Tables created for {self.driver.value}[/green]")

    def verify_connection(self) -> bool:
        """Verify database connection."""
        return self.factory.verify_connection(self.driver)

    def run_simple_scenario(self) -> list[BenchmarkResult]:
        """Run simple query benchmarks."""
        scenario = SimpleQueryScenario(row_counts=self.bench_config.row_counts)
        results = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            operations = scenario.get_sync_operations()
            task = progress.add_task(
                f"[cyan]Running simple queries ({self.driver.value})...",
                total=len(operations),
            )

            for op_name, op_func, op_kwargs in operations:
                times = []
                errors = 0

                # Warmup
                for _ in range(self.bench_config.warmup_iterations):
                    try:
                        with self.factory.sync_session(self.driver) as session:
                            op_func(session, **op_kwargs)
                    except Exception:
                        pass

                # Benchmark
                for _ in range(self.bench_config.benchmark_iterations):
                    try:
                        with Timer() as t:
                            with self.factory.sync_session(self.driver) as session:
                                op_func(session, **op_kwargs)
                        times.append(t.elapsed_ms)
                    except Exception:
                        errors += 1

                result = BenchmarkResult(
                    scenario="simple",
                    operation=op_name,
                    driver=self.driver.value,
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

    def run_transaction_scenario(self) -> list[BenchmarkResult]:
        """Run transaction benchmarks."""
        scenario = TransactionScenario(batch_sizes=self.bench_config.batch_sizes)
        results = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            operations = scenario.get_sync_operations()
            task = progress.add_task(
                f"[cyan]Running transactions ({self.driver.value})...",
                total=len(operations),
            )

            for op_name, op_func, op_kwargs in operations:
                times = []
                errors = 0

                # Warmup
                for _ in range(self.bench_config.warmup_iterations):
                    try:
                        with self.factory.sync_session(self.driver) as session:
                            op_func(session, **op_kwargs)
                    except Exception:
                        pass

                # Benchmark (fewer iterations for write operations)
                iterations = min(self.bench_config.benchmark_iterations, 50)
                for _ in range(iterations):
                    try:
                        with Timer() as t:
                            with self.factory.sync_session(self.driver) as session:
                                op_func(session, **op_kwargs)
                        times.append(t.elapsed_ms)
                    except Exception:
                        errors += 1

                result = BenchmarkResult(
                    scenario="transaction",
                    operation=op_name,
                    driver=self.driver.value,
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

    def run_concurrent_scenario(self) -> list[BenchmarkResult]:
        """Run concurrent query benchmarks."""
        scenario = ConcurrentScenario(concurrency_levels=self.bench_config.concurrency_levels)
        results = []

        session_maker = self.factory.get_sync_session_maker(self.driver)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            operations = scenario.get_operations()
            total_tests = len(operations) * len(self.bench_config.concurrency_levels)
            task = progress.add_task(
                f"[cyan]Running concurrent tests ({self.driver.value})...",
                total=total_tests,
            )

            for op_name, op_func in operations:
                for concurrency in self.bench_config.concurrency_levels:
                    iterations_per_worker = max(
                        10, self.bench_config.benchmark_iterations // concurrency
                    )

                    result = scenario.run_concurrent_sync(
                        session_maker=session_maker,
                        query_func=op_func,
                        concurrency=concurrency,
                        iterations_per_worker=iterations_per_worker,
                    )
                    result.driver = self.driver.value
                    result.operation = f"{op_name}_c{concurrency}"

                    results.append(result)
                    progress.advance(task)

        self.results.extend(results)
        return results

    def run_workload_scenario(self) -> list[BenchmarkResult]:
        """Run realistic workload benchmarks."""
        scenario = WorkloadScenario(
            workload_mixes=self.bench_config.workload_mixes,
            operations_per_test=min(self.bench_config.benchmark_iterations * 5, 500),
        )
        results = []

        session_maker = self.factory.get_sync_session_maker(self.driver)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            total_tests = len(self.bench_config.workload_mixes) * 2  # Single + concurrent
            task = progress.add_task(
                f"[cyan]Running workload tests ({self.driver.value})...",
                total=total_tests,
            )

            for read_ratio, write_ratio in self.bench_config.workload_mixes:
                # Single-threaded workload
                result = scenario.run_workload_sync(
                    session_maker=session_maker,
                    read_ratio=read_ratio,
                    write_ratio=write_ratio,
                    total_operations=scenario.operations_per_test,
                )
                result.driver = self.driver.value
                results.append(result)
                progress.advance(task)

                # Concurrent workload
                for concurrency in [10, 50]:
                    if concurrency in self.bench_config.concurrency_levels:
                        result = scenario.run_concurrent_workload_sync(
                            session_maker=session_maker,
                            read_ratio=read_ratio,
                            write_ratio=write_ratio,
                            concurrency=concurrency,
                            operations_per_worker=50,
                        )
                        result.driver = self.driver.value
                        results.append(result)
                progress.advance(task)

        self.results.extend(results)
        return results

    def run_all(self) -> list[BenchmarkResult]:
        """Run all benchmark scenarios."""
        console.print(f"\n[bold blue]Running benchmarks for {self.driver.value}[/bold blue]\n")

        self.setup()

        self.run_simple_scenario()
        self.run_transaction_scenario()
        self.run_concurrent_scenario()
        self.run_workload_scenario()

        console.print(
            f"\n[green]Completed {len(self.results)} benchmark tests for {self.driver.value}[/green]"
        )

        return self.results

    def cleanup(self) -> None:
        """Cleanup resources."""
        self.factory.close_all_sync()
