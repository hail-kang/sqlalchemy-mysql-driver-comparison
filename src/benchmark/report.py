"""Benchmark result analysis and report generation."""

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Benchmark Result Analysis and Reporting")
console = Console()


def load_results(results_dir: Path) -> pd.DataFrame:
    """Load all benchmark results from directory."""
    all_results = []

    for json_file in results_dir.glob("benchmark_*.json"):
        with open(json_file) as f:
            data = json.load(f)
            run_id = data.get("run_id", json_file.stem)
            timestamp = data.get("timestamp", "")

            for result in data.get("results", []):
                result["run_id"] = run_id
                result["timestamp"] = timestamp
                all_results.append(result)

    if not all_results:
        return pd.DataFrame()

    return pd.DataFrame(all_results)


def analyze_driver_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """Analyze and compare drivers across operations."""
    if df.empty:
        return df

    # Group by scenario, operation, driver
    grouped = (
        df.groupby(["scenario", "operation", "driver"])
        .agg(
            {
                "avg_time_ms": "mean",
                "p95_time_ms": "mean",
                "p99_time_ms": "mean",
                "throughput": "mean",
                "errors": "sum",
                "iterations": "sum",
            }
        )
        .reset_index()
    )

    return grouped


def find_winner_by_operation(df: pd.DataFrame) -> pd.DataFrame:
    """Find the fastest driver for each operation."""
    if df.empty:
        return df

    grouped = analyze_driver_comparison(df)

    winners = []
    for (scenario, operation), group in grouped.groupby(["scenario", "operation"]):
        if len(group) > 1:
            fastest = group.loc[group["avg_time_ms"].idxmin()]
            slowest = group.loc[group["avg_time_ms"].idxmax()]

            improvement = (
                (slowest["avg_time_ms"] - fastest["avg_time_ms"]) / slowest["avg_time_ms"] * 100
            )

            winners.append(
                {
                    "scenario": scenario,
                    "operation": operation,
                    "winner": fastest["driver"],
                    "winner_avg_ms": fastest["avg_time_ms"],
                    "runner_up": slowest["driver"],
                    "runner_up_avg_ms": slowest["avg_time_ms"],
                    "improvement_pct": improvement,
                }
            )

    return pd.DataFrame(winners)


def generate_executor_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compare sync drivers with their executor variants.

    This is the key analysis for determining if mysqlclient + run_in_executor
    beats native async drivers.
    """
    if df.empty:
        return df

    # Separate executor and non-executor results
    executor_results = df[df["driver"].str.contains("_executor", na=False)].copy()
    executor_results["base_driver"] = executor_results["driver"].str.replace("_executor", "")

    async_results = df[df["driver"].isin(["aiomysql", "asyncmy"])].copy()

    comparisons = []

    for (scenario, operation), exec_group in executor_results.groupby(["scenario", "operation"]):
        async_group = async_results[
            (async_results["scenario"] == scenario) & (async_results["operation"] == operation)
        ]

        for _, exec_row in exec_group.iterrows():
            exec_driver = exec_row["driver"]
            exec_avg = exec_row["avg_time_ms"]

            for _, async_row in async_group.iterrows():
                async_driver = async_row["driver"]
                async_avg = async_row["avg_time_ms"]

                diff_pct = ((async_avg - exec_avg) / async_avg) * 100

                comparisons.append(
                    {
                        "scenario": scenario,
                        "operation": operation,
                        "executor_driver": exec_driver,
                        "executor_avg_ms": exec_avg,
                        "async_driver": async_driver,
                        "async_avg_ms": async_avg,
                        "difference_pct": diff_pct,
                        "executor_faster": exec_avg < async_avg,
                    }
                )

    return pd.DataFrame(comparisons)


def print_driver_summary(df: pd.DataFrame) -> None:
    """Print overall driver performance summary."""
    if df.empty:
        console.print("[yellow]No data available[/yellow]")
        return

    grouped = (
        df.groupby("driver")
        .agg(
            {
                "avg_time_ms": "mean",
                "p95_time_ms": "mean",
                "throughput": "mean",
                "errors": "sum",
            }
        )
        .reset_index()
    )

    table = Table(title="Driver Performance Summary", show_header=True)
    table.add_column("Driver", style="cyan")
    table.add_column("Avg Time (ms)", justify="right")
    table.add_column("P95 Time (ms)", justify="right")
    table.add_column("Avg Throughput", justify="right")
    table.add_column("Total Errors", justify="right")

    for _, row in grouped.sort_values("avg_time_ms").iterrows():
        table.add_row(
            row["driver"],
            f"{row['avg_time_ms']:.2f}",
            f"{row['p95_time_ms']:.2f}",
            f"{row['throughput']:.1f}/s",
            str(int(row["errors"])),
        )

    console.print(table)


def print_executor_comparison(df: pd.DataFrame) -> None:
    """Print executor vs async driver comparison."""
    comparison = generate_executor_comparison(df)

    if comparison.empty:
        console.print("[yellow]No executor comparison data available[/yellow]")
        return

    table = Table(
        title="Executor vs Async Driver Comparison",
        show_header=True,
        caption="Positive % = executor is faster",
    )
    table.add_column("Operation", style="cyan")
    table.add_column("Executor Driver")
    table.add_column("Executor Avg (ms)", justify="right")
    table.add_column("Async Driver")
    table.add_column("Async Avg (ms)", justify="right")
    table.add_column("Difference", justify="right")
    table.add_column("Winner", style="green")

    for _, row in comparison.iterrows():
        diff_str = f"{row['difference_pct']:+.1f}%"
        if row["executor_faster"]:
            diff_style = "[green]" + diff_str + "[/green]"
            winner = row["executor_driver"]
        else:
            diff_style = "[red]" + diff_str + "[/red]"
            winner = row["async_driver"]

        table.add_row(
            f"{row['scenario']}/{row['operation']}",
            row["executor_driver"],
            f"{row['executor_avg_ms']:.2f}",
            row["async_driver"],
            f"{row['async_avg_ms']:.2f}",
            diff_style,
            winner,
        )

    console.print(table)

    # Summary statistics
    executor_wins = comparison["executor_faster"].sum()
    total = len(comparison)

    console.print("\n[bold]Summary:[/bold]")
    console.print(
        f"  Executor faster: {executor_wins}/{total} ({executor_wins / total * 100:.1f}%)"
    )
    console.print(
        f"  Async faster: {total - executor_wins}/{total} ({(total - executor_wins) / total * 100:.1f}%)"
    )

    if executor_wins > total / 2:
        console.print(
            "\n[green bold]Conclusion: Sync drivers via run_in_executor tend to be faster![/green bold]"
        )
    else:
        console.print(
            "\n[blue bold]Conclusion: Native async drivers tend to be faster![/blue bold]"
        )


def print_scenario_breakdown(df: pd.DataFrame) -> None:
    """Print performance breakdown by scenario."""
    if df.empty:
        return

    for scenario in df["scenario"].unique():
        scenario_df = df[df["scenario"] == scenario]

        table = Table(title=f"Scenario: {scenario}", show_header=True)
        table.add_column("Operation", style="cyan")
        table.add_column("Driver", style="magenta")
        table.add_column("Avg (ms)", justify="right")
        table.add_column("P95 (ms)", justify="right")
        table.add_column("Throughput", justify="right")

        for operation in sorted(scenario_df["operation"].unique()):
            op_df = scenario_df[scenario_df["operation"] == operation]
            first = True

            for _, row in op_df.sort_values("avg_time_ms").iterrows():
                table.add_row(
                    operation if first else "",
                    row["driver"],
                    f"{row['avg_time_ms']:.2f}",
                    f"{row['p95_time_ms']:.2f}",
                    f"{row['throughput']:.1f}/s",
                )
                first = False

        console.print(table)
        console.print()


def generate_markdown_report(df: pd.DataFrame, output_path: Path) -> None:
    """Generate a detailed markdown report."""
    if df.empty:
        console.print("[yellow]No data to generate report[/yellow]")
        return

    lines = [
        "# MySQL Driver Performance Benchmark Report",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Executive Summary",
        "",
    ]

    # Overall winner analysis
    grouped = df.groupby("driver")["avg_time_ms"].mean().sort_values()
    fastest = grouped.index[0]
    slowest = grouped.index[-1]

    lines.extend(
        [
            f"- **Fastest overall driver**: {fastest} (avg {grouped[fastest]:.2f}ms)",
            f"- **Slowest overall driver**: {slowest} (avg {grouped[slowest]:.2f}ms)",
            "",
        ]
    )

    # Executor comparison summary
    comparison = generate_executor_comparison(df)
    if not comparison.empty:
        executor_wins = comparison["executor_faster"].sum()
        total = len(comparison)

        lines.extend(
            [
                "### Executor vs Async Comparison",
                "",
                f"- Executor faster in **{executor_wins}/{total}** ({executor_wins / total * 100:.1f}%) cases",
                f"- Native async faster in **{total - executor_wins}/{total}** ({(total - executor_wins) / total * 100:.1f}%) cases",
                "",
            ]
        )

    # Driver comparison table
    lines.extend(
        [
            "## Driver Performance Summary",
            "",
            "| Driver | Avg Time (ms) | P95 Time (ms) | Throughput (ops/s) |",
            "|--------|---------------|---------------|-------------------|",
        ]
    )

    summary = (
        df.groupby("driver")
        .agg(
            {
                "avg_time_ms": "mean",
                "p95_time_ms": "mean",
                "throughput": "mean",
            }
        )
        .reset_index()
        .sort_values("avg_time_ms")
    )

    for _, row in summary.iterrows():
        lines.append(
            f"| {row['driver']} | {row['avg_time_ms']:.2f} | "
            f"{row['p95_time_ms']:.2f} | {row['throughput']:.1f} |"
        )

    lines.append("")

    # Detailed scenario breakdown
    lines.extend(
        [
            "## Detailed Results by Scenario",
            "",
        ]
    )

    for scenario in sorted(df["scenario"].unique()):
        lines.extend(
            [
                f"### {scenario.title()} Scenario",
                "",
                "| Operation | Driver | Avg (ms) | P95 (ms) | P99 (ms) | Throughput |",
                "|-----------|--------|----------|----------|----------|------------|",
            ]
        )

        scenario_df = df[df["scenario"] == scenario]
        for operation in sorted(scenario_df["operation"].unique()):
            op_df = scenario_df[scenario_df["operation"] == operation]
            for _, row in op_df.sort_values("avg_time_ms").iterrows():
                lines.append(
                    f"| {operation} | {row['driver']} | "
                    f"{row['avg_time_ms']:.2f} | {row['p95_time_ms']:.2f} | "
                    f"{row['p99_time_ms']:.2f} | {row['throughput']:.1f}/s |"
                )

        lines.append("")

    # Analysis section
    lines.extend(
        [
            "## Analysis",
            "",
            "### Why might mysqlclient be faster?",
            "",
            "1. **C Extension Performance**: mysqlclient is a thin wrapper around "
            "libmysqlclient (C library), minimizing Python overhead.",
            "",
            "2. **GIL Release**: The C extension releases the GIL during network I/O, "
            "allowing true parallelism in thread pools.",
            "",
            "3. **Protocol Implementation**: libmysqlclient has decades of optimization "
            "for the MySQL wire protocol.",
            "",
            "4. **Event Loop Overhead**: Async drivers add asyncio scheduling overhead "
            "that can outweigh I/O benefits for fast queries.",
            "",
            "### When to use each approach",
            "",
            "- **mysqlclient + run_in_executor**: Best for CPU-bound apps with database "
            "access, or when queries are fast (<10ms).",
            "",
            "- **Native async (aiomysql/asyncmy)**: Best for I/O-bound apps with slow "
            "queries, many concurrent connections, or pure async codebases.",
            "",
        ]
    )

    # Write report
    with open(output_path, "w") as f:
        f.write("\n".join(lines))

    console.print(f"[green]Report saved to: {output_path}[/green]")


@app.command()
def analyze(
    results_dir: Path = typer.Option(
        Path("results"),
        "--input",
        "-i",
        help="Directory containing benchmark results",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Output path for markdown report",
    ),
) -> None:
    """Analyze benchmark results and generate report."""
    df = load_results(results_dir)

    if df.empty:
        console.print(f"[red]No results found in {results_dir}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]Loaded {len(df)} benchmark results[/green]\n")

    # Print summaries
    print_driver_summary(df)
    console.print()

    print_executor_comparison(df)
    console.print()

    print_scenario_breakdown(df)

    # Generate markdown report
    if output:
        generate_markdown_report(df, output)
    else:
        # Default output
        output_path = results_dir / "RESULTS.md"
        generate_markdown_report(df, output_path)


@app.command()
def compare(
    run1: str = typer.Argument(..., help="First run ID to compare"),
    run2: str = typer.Argument(..., help="Second run ID to compare"),
    results_dir: Path = typer.Option(
        Path("results"),
        "--input",
        "-i",
        help="Directory containing benchmark results",
    ),
) -> None:
    """Compare two benchmark runs."""
    df = load_results(results_dir)

    if df.empty:
        console.print("[red]No results found[/red]")
        raise typer.Exit(1)

    df1 = df[df["run_id"].str.contains(run1)]
    df2 = df[df["run_id"].str.contains(run2)]

    if df1.empty:
        console.print(f"[red]No results found for run: {run1}[/red]")
        raise typer.Exit(1)

    if df2.empty:
        console.print(f"[red]No results found for run: {run2}[/red]")
        raise typer.Exit(1)

    console.print(f"Comparing {run1} vs {run2}\n")

    # Create comparison table
    table = Table(title="Run Comparison", show_header=True)
    table.add_column("Operation")
    table.add_column("Driver")
    table.add_column(f"{run1[:20]} Avg (ms)", justify="right")
    table.add_column(f"{run2[:20]} Avg (ms)", justify="right")
    table.add_column("Change", justify="right")

    merged = pd.merge(
        df1[["scenario", "operation", "driver", "avg_time_ms"]],
        df2[["scenario", "operation", "driver", "avg_time_ms"]],
        on=["scenario", "operation", "driver"],
        suffixes=("_1", "_2"),
    )

    for _, row in merged.iterrows():
        change = ((row["avg_time_ms_2"] - row["avg_time_ms_1"]) / row["avg_time_ms_1"]) * 100
        change_str = f"{change:+.1f}%"

        if change < -5:
            change_str = f"[green]{change_str}[/green]"
        elif change > 5:
            change_str = f"[red]{change_str}[/red]"

        table.add_row(
            f"{row['scenario']}/{row['operation']}",
            row["driver"],
            f"{row['avg_time_ms_1']:.2f}",
            f"{row['avg_time_ms_2']:.2f}",
            change_str,
        )

    console.print(table)


def main():
    """Entry point for report CLI."""
    app()


if __name__ == "__main__":
    main()
