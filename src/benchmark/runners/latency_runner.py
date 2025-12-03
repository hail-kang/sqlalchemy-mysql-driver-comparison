"""Runner for latency simulation benchmarks."""

from rich.console import Console
from rich.table import Table

from ..config import DatabaseConfig, DriverType
from ..database import DatabaseFactory
from ..scenarios.base import BenchmarkResult
from ..scenarios.latency import LatencySimulationScenario

console = Console()


class LatencyBenchmarkRunner:
    """
    Runner for latency simulation benchmarks.

    Tests:
    1. Slow queries with different latencies
    2. High concurrency with slow queries
    3. Thread pool exhaustion scenarios
    4. Comparison between executor and native async
    """

    def __init__(
        self,
        db_config: DatabaseConfig | None = None,
        slow_query_delays: list[float] | None = None,
        concurrency_levels: list[int] | None = None,
        executor_pool_sizes: list[int] | None = None,
    ):
        self.db_config = db_config or DatabaseConfig.from_env()
        self.factory = DatabaseFactory(self.db_config)
        self.scenario = LatencySimulationScenario(
            slow_query_delays=slow_query_delays or [0.05, 0.1, 0.2, 0.5],
            concurrency_levels=concurrency_levels or [10, 50, 100],
        )
        self.executor_pool_sizes = executor_pool_sizes or [10, 20, 50]
        self.results: list[BenchmarkResult] = []

    async def verify_connections(self) -> dict[str, bool]:
        """Verify all driver connections."""
        status = {}
        for driver in [DriverType.MYSQLCLIENT, DriverType.AIOMYSQL, DriverType.ASYNCMY]:
            try:
                ok = await self.factory.verify_connection_async(driver)
                status[driver.value] = ok
            except Exception as e:
                console.print(f"[red]Error verifying {driver.value}: {e}[/red]")
                status[driver.value] = False
        return status

    async def run_slow_query_comparison(
        self,
        delay_seconds: float,
        concurrency: int,
        iterations: int = 5,
    ) -> list[BenchmarkResult]:
        """
        Compare slow query performance between executor and native async.
        """
        results = []

        console.print(
            f"\n[bold cyan]Testing slow queries: {delay_seconds * 1000:.0f}ms delay, "
            f"concurrency={concurrency}[/bold cyan]"
        )

        # Test 1: mysqlclient + executor with different pool sizes
        for pool_size in self.executor_pool_sizes:
            try:
                session_maker = self.factory.get_sync_session_maker(DriverType.MYSQLCLIENT)
                result = await self.scenario.run_sync_slow_in_executor(
                    session_maker=session_maker,
                    delay_seconds=delay_seconds,
                    concurrency=concurrency,
                    iterations_per_worker=iterations,
                    executor_pool_size=pool_size,
                )
                result.driver = f"mysqlclient_executor_pool{pool_size}"
                results.append(result)
                console.print(
                    f"  mysqlclient_executor (pool={pool_size}): "
                    f"avg={result.avg_time_ms:.1f}ms, "
                    f"total={result.params.get('total_time_seconds', 0):.2f}s"
                )
            except Exception as e:
                console.print(f"  [red]mysqlclient_executor (pool={pool_size}): {e}[/red]")

        # Test 2: Native async drivers
        for driver in [DriverType.AIOMYSQL, DriverType.ASYNCMY]:
            try:
                session_maker = self.factory.get_async_session_maker(driver)
                result = await self.scenario.run_concurrent_slow_async(
                    session_maker=session_maker,
                    delay_seconds=delay_seconds,
                    concurrency=concurrency,
                    iterations_per_worker=iterations,
                )
                result.driver = driver.value
                results.append(result)
                console.print(
                    f"  {driver.value}: "
                    f"avg={result.avg_time_ms:.1f}ms, "
                    f"total={result.params.get('total_time_seconds', 0):.2f}s"
                )
            except Exception as e:
                console.print(f"  [red]{driver.value}: {e}[/red]")

        self.results.extend(results)
        return results

    async def run_pool_exhaustion_test(
        self,
        delay_seconds: float,
        concurrency: int,
        executor_pool_size: int,
    ) -> list[BenchmarkResult]:
        """
        Test pool exhaustion scenario.

        When concurrency > pool_size, executor requests queue up.
        Native async should not have this limitation.
        """
        results = []

        console.print(
            f"\n[bold yellow]Pool Exhaustion Test: {delay_seconds * 1000:.0f}ms delay, "
            f"concurrency={concurrency}, pool_size={executor_pool_size}[/bold yellow]"
        )

        # Executor test
        try:
            session_maker = self.factory.get_sync_session_maker(DriverType.MYSQLCLIENT)
            result = await self.scenario.test_pool_exhaustion_executor(
                session_maker=session_maker,
                delay_seconds=delay_seconds,
                concurrency=concurrency,
                executor_pool_size=executor_pool_size,
            )
            result.driver = f"mysqlclient_executor_pool{executor_pool_size}"
            results.append(result)

            theoretical_time = result.params.get("theoretical_min_time", 0)
            actual_time = result.params.get("total_time_seconds", 0)
            console.print(
                f"  Executor (pool={executor_pool_size}): "
                f"total={actual_time:.2f}s (theoretical min: {theoretical_time:.2f}s)"
            )
        except Exception as e:
            console.print(f"  [red]Executor error: {e}[/red]")

        # Native async test
        for driver in [DriverType.AIOMYSQL, DriverType.ASYNCMY]:
            try:
                session_maker = self.factory.get_async_session_maker(driver)
                result = await self.scenario.test_pool_exhaustion_async(
                    session_maker=session_maker,
                    delay_seconds=delay_seconds,
                    concurrency=concurrency,
                )
                result.driver = driver.value
                results.append(result)

                theoretical_time = result.params.get("theoretical_min_time", 0)
                actual_time = result.params.get("total_time_seconds", 0)
                console.print(
                    f"  {driver.value}: "
                    f"total={actual_time:.2f}s (theoretical min: {theoretical_time:.2f}s)"
                )
            except Exception as e:
                console.print(f"  [red]{driver.value}: {e}[/red]")

        self.results.extend(results)
        return results

    async def run_all_latency_tests(self) -> list[BenchmarkResult]:
        """Run comprehensive latency tests."""
        console.print("\n[bold green]Starting Latency Simulation Benchmarks[/bold green]")
        console.print("=" * 60)

        # Verify connections
        status = await self.verify_connections()
        console.print("\nDriver Status:")
        for driver, ok in status.items():
            status_str = "[green]OK[/green]" if ok else "[red]FAILED[/red]"
            console.print(f"  {driver}: {status_str}")

        if not any(status.values()):
            console.print("[red]No drivers available![/red]")
            return []

        # Test 1: Slow query comparison with different latencies
        console.print("\n[bold]Test 1: Slow Query Performance[/bold]")
        for delay in self.scenario.slow_query_delays:
            for concurrency in [10, 50, 100]:
                await self.run_slow_query_comparison(
                    delay_seconds=delay,
                    concurrency=concurrency,
                    iterations=3,
                )

        # Test 2: Pool exhaustion scenarios
        console.print("\n[bold]Test 2: Pool Exhaustion Scenarios[/bold]")
        exhaustion_tests = [
            # (delay, concurrency, pool_size)
            (0.1, 100, 10),  # 100 requests, pool=10 -> 10 batches
            (0.1, 100, 50),  # 100 requests, pool=50 -> 2 batches
            (0.2, 200, 20),  # 200 requests, pool=20 -> 10 batches
        ]

        for delay, concurrency, pool_size in exhaustion_tests:
            await self.run_pool_exhaustion_test(delay, concurrency, pool_size)

        return self.results

    def print_summary(self) -> None:
        """Print summary of latency test results."""
        if not self.results:
            console.print("[yellow]No results to summarize[/yellow]")
            return

        console.print("\n" + "=" * 60)
        console.print("[bold green]Latency Test Summary[/bold green]")

        # Group by operation type
        by_operation: dict[str, list[BenchmarkResult]] = {}
        for r in self.results:
            op_key = r.operation.rsplit("_pool", 1)[0]  # Remove pool suffix for grouping
            if op_key not in by_operation:
                by_operation[op_key] = []
            by_operation[op_key].append(r)

        table = Table(title="Performance Comparison", show_header=True)
        table.add_column("Operation", style="cyan")
        table.add_column("Driver", style="magenta")
        table.add_column("Avg (ms)", justify="right")
        table.add_column("P99 (ms)", justify="right")
        table.add_column("Total Time (s)", justify="right")
        table.add_column("Throughput", justify="right")

        for op_key in sorted(by_operation.keys()):
            results = sorted(by_operation[op_key], key=lambda x: x.avg_time_ms)
            first = True
            for r in results:
                total_time = r.params.get("total_time_seconds", 0)
                table.add_row(
                    op_key if first else "",
                    r.driver,
                    f"{r.avg_time_ms:.1f}",
                    f"{r.p99_time_ms:.1f}",
                    f"{total_time:.2f}",
                    f"{r.throughput:.1f}/s",
                )
                first = False

        console.print(table)

    async def cleanup(self) -> None:
        """Cleanup resources."""
        await self.factory.close_all()


async def run_latency_benchmarks(
    slow_query_delays: list[float] | None = None,
    concurrency_levels: list[int] | None = None,
    executor_pool_sizes: list[int] | None = None,
) -> list[BenchmarkResult]:
    """Convenience function to run latency benchmarks."""
    runner = LatencyBenchmarkRunner(
        slow_query_delays=slow_query_delays,
        concurrency_levels=concurrency_levels,
        executor_pool_sizes=executor_pool_sizes,
    )

    try:
        results = await runner.run_all_latency_tests()
        runner.print_summary()
        return results
    finally:
        await runner.cleanup()
