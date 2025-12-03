"""Main benchmark runner CLI."""

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .config import (
    SCENARIO_PRESETS,
    DatabaseConfig,
    DriverType,
)
from .database import DatabaseFactory
from .runners.async_runner import AsyncRunner
from .runners.latency_runner import LatencyBenchmarkRunner
from .runners.sync_runner import SyncRunner
from .scenarios.base import BenchmarkResult

app = typer.Typer(help="MySQL Driver Performance Benchmark")
console = Console()


def save_results(
    results: list[BenchmarkResult],
    output_dir: Path,
    run_id: str,
) -> Path:
    """Save benchmark results to JSON file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / f"benchmark_{run_id}.json"

    data = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(),
        "results": [r.to_dict() for r in results],
    }

    with open(output_file, "w") as f:
        json.dump(data, f, indent=2, default=str)

    return output_file


def print_summary(results: list[BenchmarkResult]) -> None:
    """Print summary table of benchmark results."""
    # Group results by scenario and operation
    grouped: dict[str, dict[str, list[BenchmarkResult]]] = {}

    for r in results:
        key = f"{r.scenario}/{r.operation}"
        if key not in grouped:
            grouped[key] = {}
        if r.driver not in grouped[key]:
            grouped[key][r.driver] = []
        grouped[key][r.driver].append(r)

    # Create summary table
    table = Table(title="Benchmark Summary", show_header=True)
    table.add_column("Scenario/Operation", style="cyan")
    table.add_column("Driver", style="magenta")
    table.add_column("Avg (ms)", justify="right")
    table.add_column("P95 (ms)", justify="right")
    table.add_column("P99 (ms)", justify="right")
    table.add_column("Throughput", justify="right")
    table.add_column("Errors", justify="right")

    for key in sorted(grouped.keys()):
        drivers = grouped[key]
        first = True
        for driver in sorted(drivers.keys()):
            results_list = drivers[driver]
            # Average across multiple results for same driver/operation
            avg_time = sum(r.avg_time_ms for r in results_list) / len(results_list)
            p95_time = sum(r.p95_time_ms for r in results_list) / len(results_list)
            p99_time = sum(r.p99_time_ms for r in results_list) / len(results_list)
            throughput = sum(r.throughput for r in results_list) / len(results_list)
            errors = sum(r.errors for r in results_list)

            table.add_row(
                key if first else "",
                driver,
                f"{avg_time:.2f}",
                f"{p95_time:.2f}",
                f"{p99_time:.2f}",
                f"{throughput:.1f}/s",
                str(errors) if errors > 0 else "-",
            )
            first = False

    console.print(table)


def print_comparison(results: list[BenchmarkResult]) -> None:
    """Print driver comparison for key metrics."""
    # Group by operation
    by_operation: dict[str, dict[str, BenchmarkResult]] = {}

    for r in results:
        op_key = f"{r.scenario}/{r.operation}"
        if op_key not in by_operation:
            by_operation[op_key] = {}
        by_operation[op_key][r.driver] = r

    # Find operations with multiple drivers
    comparable = {k: v for k, v in by_operation.items() if len(v) > 1}

    if not comparable:
        return

    console.print("\n[bold]Driver Comparison (lower is better)[/bold]\n")

    table = Table(show_header=True)
    table.add_column("Operation", style="cyan")

    # Get all unique drivers
    all_drivers = set()
    for drivers in comparable.values():
        all_drivers.update(drivers.keys())

    for driver in sorted(all_drivers):
        table.add_column(driver, justify="right")

    table.add_column("Winner", style="green")

    for op_key in sorted(comparable.keys())[:20]:  # Limit to top 20
        drivers = comparable[op_key]
        row = [op_key]

        times = {}
        for driver in sorted(all_drivers):
            if driver in drivers:
                avg = drivers[driver].avg_time_ms
                times[driver] = avg
                row.append(f"{avg:.2f}")
            else:
                row.append("-")

        # Determine winner
        if times:
            winner = min(times.keys(), key=lambda d: times[d])
            row.append(winner)
        else:
            row.append("-")

        table.add_row(*row)

    console.print(table)


@app.command()
def run(
    drivers: list[str] | None = typer.Option(
        None,
        "--driver",
        "-d",
        help="Drivers to test (mysqlclient, pymysql, aiomysql, asyncmy). Can specify multiple.",
    ),
    scenarios: list[str] | None = typer.Option(
        None,
        "--scenario",
        "-s",
        help="Scenarios to run (simple, transaction, concurrent, workload). Can specify multiple.",
    ),
    preset: str = typer.Option(
        "standard",
        "--preset",
        "-p",
        help="Benchmark preset (quick, standard, thorough)",
    ),
    include_executor: bool = typer.Option(
        True,
        "--include-executor/--no-executor",
        help="Include sync drivers via run_in_executor test",
    ),
    output_dir: Path = typer.Option(
        Path("results"),
        "--output",
        "-o",
        help="Output directory for results",
    ),
    iterations: int | None = typer.Option(
        None,
        "--iterations",
        "-i",
        help="Override number of benchmark iterations",
    ),
) -> None:
    """
    Run MySQL driver performance benchmarks.

    Examples:
        # Run all drivers with standard preset
        benchmark run

        # Quick test with specific drivers
        benchmark run -d mysqlclient -d aiomysql -p quick

        # Test only simple queries
        benchmark run -s simple

        # Full comparison including executor tests
        benchmark run --include-executor
    """
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]

    console.print(f"[bold green]Starting benchmark run: {run_id}[/bold green]\n")

    # Setup configuration
    if preset not in SCENARIO_PRESETS:
        console.print(f"[red]Unknown preset: {preset}[/red]")
        raise typer.Exit(1)

    bench_config = SCENARIO_PRESETS[preset]
    bench_config.output_dir = output_dir

    if iterations:
        bench_config.benchmark_iterations = iterations

    db_config = DatabaseConfig.from_env()

    # Determine which drivers to test
    if drivers:
        try:
            selected_drivers = [DriverType(d) for d in drivers]
        except ValueError as e:
            console.print(f"[red]Invalid driver: {e}[/red]")
            raise typer.Exit(1)
    else:
        selected_drivers = list(DriverType)

    console.print(f"Drivers: {[d.value for d in selected_drivers]}")
    console.print(f"Preset: {preset}")
    console.print(f"Iterations: {bench_config.benchmark_iterations}")
    console.print(f"Include executor test: {include_executor}\n")

    all_results: list[BenchmarkResult] = []

    # Run sync drivers
    sync_drivers = [d for d in selected_drivers if not d.is_async]
    for driver in sync_drivers:
        try:
            runner = SyncRunner(driver, db_config, bench_config)
            if not runner.verify_connection():
                console.print(f"[yellow]Skipping {driver.value}: connection failed[/yellow]")
                continue

            results = runner.run_all()
            all_results.extend(results)
            runner.cleanup()
        except Exception as e:
            console.print(f"[red]Error running {driver.value}: {e}[/red]")

    # Run async drivers
    async def run_async_benchmarks():
        async_results = []

        # Native async drivers
        async_drivers = [d for d in selected_drivers if d.is_async]
        for driver in async_drivers:
            try:
                runner = AsyncRunner(driver, db_config, bench_config)
                if not await runner.verify_connection_async():
                    console.print(f"[yellow]Skipping {driver.value}: connection failed[/yellow]")
                    continue

                results = await runner.run_all()
                async_results.extend(results)
                await runner.cleanup()
            except Exception as e:
                console.print(f"[red]Error running {driver.value}: {e}[/red]")

        # Sync drivers via executor (key comparison test)
        if include_executor:
            for driver in sync_drivers:
                try:
                    console.print(
                        f"\n[bold yellow]Testing {driver.value} via run_in_executor[/bold yellow]"
                    )
                    runner = AsyncRunner(driver, db_config, bench_config, use_executor=True)
                    results = await runner.run_all()
                    async_results.extend(results)
                    await runner.cleanup()
                except Exception as e:
                    console.print(f"[red]Error running {driver.value} via executor: {e}[/red]")

        return async_results

    async_results = asyncio.run(run_async_benchmarks())
    all_results.extend(async_results)

    # Save results
    if all_results:
        output_file = save_results(all_results, output_dir, run_id)
        console.print(f"\n[green]Results saved to: {output_file}[/green]")

        # Print summary
        print_summary(all_results)

        # Print comparison
        print_comparison(all_results)
    else:
        console.print("[yellow]No benchmark results collected[/yellow]")


@app.command()
def verify(
    driver: str | None = typer.Option(
        None,
        "--driver",
        "-d",
        help="Specific driver to verify",
    ),
) -> None:
    """Verify database connections for all or specific driver."""
    db_config = DatabaseConfig.from_env()
    factory = DatabaseFactory(db_config)

    if driver:
        try:
            d = DriverType(driver)
            drivers_to_check = [d]
        except ValueError:
            console.print(f"[red]Invalid driver: {driver}[/red]")
            raise typer.Exit(1)
    else:
        drivers_to_check = list(DriverType)

    table = Table(title="Connection Status", show_header=True)
    table.add_column("Driver", style="cyan")
    table.add_column("Type")
    table.add_column("Status")

    for d in drivers_to_check:
        driver_type = "async" if d.is_async else "sync"
        try:
            success = factory.verify_connection(d)
            status = "[green]OK[/green]" if success else "[red]FAILED[/red]"
        except Exception as e:
            status = f"[red]ERROR: {e}[/red]"

        table.add_row(d.value, driver_type, status)

    console.print(table)
    factory.close_all_sync()


@app.command()
def list_drivers() -> None:
    """List available MySQL drivers."""
    table = Table(title="Available MySQL Drivers", show_header=True)
    table.add_column("Driver", style="cyan")
    table.add_column("Type")
    table.add_column("SQLAlchemy Scheme")
    table.add_column("Description")

    descriptions = {
        DriverType.MYSQLCLIENT: "C extension (libmysqlclient), fastest sync",
        DriverType.PYMYSQL: "Pure Python, portable",
        DriverType.AIOMYSQL: "Async, based on PyMySQL",
        DriverType.ASYNCMY: "Async, Cython-based, faster than aiomysql",
    }

    for driver in DriverType:
        table.add_row(
            driver.value,
            "async" if driver.is_async else "sync",
            driver.sqlalchemy_scheme,
            descriptions.get(driver, ""),
        )

    console.print(table)


@app.command()
def latency(
    delays: list[float] | None = typer.Option(
        None,
        "--delay",
        help="Slow query delays in seconds (can specify multiple, e.g., --delay 0.1 --delay 0.5)",
    ),
    concurrency_levels: list[int] | None = typer.Option(
        None,
        "--concurrency",
        "-c",
        help="Concurrency levels to test (can specify multiple)",
    ),
    executor_pool_sizes: list[int] | None = typer.Option(
        None,
        "--pool-size",
        help="Executor pool sizes to test (can specify multiple)",
    ),
    output_dir: Path = typer.Option(
        Path("results"),
        "--output",
        "-o",
        help="Output directory for results",
    ),
) -> None:
    """
    Run latency simulation benchmarks.

    Tests how drivers perform with slow queries and high concurrency.
    Key insight: Thread pool exhaustion affects mysqlclient+executor
    while native async drivers can handle unlimited concurrent I/O.

    Examples:
        # Run with default settings
        benchmark latency

        # Test specific delays and concurrency
        benchmark latency --delay 0.1 --delay 0.5 -c 50 -c 100

        # Test pool exhaustion with different pool sizes
        benchmark latency --pool-size 10 --pool-size 50 -c 100
    """
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_latency_" + uuid.uuid4().hex[:8]

    console.print(f"[bold green]Starting latency benchmark run: {run_id}[/bold green]\n")
    console.print("[bold]This test demonstrates the key difference between:[/bold]")
    console.print("  - mysqlclient + run_in_executor (limited by thread pool)")
    console.print("  - Native async drivers (true concurrent I/O)\n")

    async def run_latency_tests():
        runner = LatencyBenchmarkRunner(
            slow_query_delays=delays,
            concurrency_levels=concurrency_levels,
            executor_pool_sizes=executor_pool_sizes,
        )

        try:
            results = await runner.run_all_latency_tests()
            runner.print_summary()
            return results
        finally:
            await runner.cleanup()

    all_results = asyncio.run(run_latency_tests())

    # Save results
    if all_results:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_file = output_dir / f"latency_{run_id}.json"

        data = {
            "run_id": run_id,
            "timestamp": datetime.now().isoformat(),
            "test_type": "latency_simulation",
            "results": [r.to_dict() for r in all_results],
        }

        with open(output_file, "w") as f:
            json.dump(data, f, indent=2, default=str)

        console.print(f"\n[green]Results saved to: {output_file}[/green]")
    else:
        console.print("[yellow]No benchmark results collected[/yellow]")


def main():
    """Entry point for CLI."""
    app()


if __name__ == "__main__":
    main()
