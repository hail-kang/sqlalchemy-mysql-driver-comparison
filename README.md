# SQLAlchemy MySQL Driver Performance Comparison

A comprehensive benchmark comparing MySQL driver performance with SQLAlchemy.

## Purpose

This project answers a critical question for async Python applications:

> **Is mysqlclient (sync) + `run_in_executor` faster than native async drivers?**

### Key Questions

1. Is wrapping a sync driver (mysqlclient) with `run_in_executor` faster than pure async drivers?
2. If so, when does this hold true, and when do async drivers win?

### TL;DR Results

| Scenario | Winner | Margin |
|----------|--------|--------|
| Fast queries (< 10ms) | mysqlclient + executor | 83.5% of cases |
| Slow queries + High concurrency | Native async | 2.5-3x faster |
| Pool exhaustion scenario | Native async | Significantly faster |

**See [RESULTS.md](RESULTS.md) for detailed analysis.**

## Drivers Compared

| Driver | Type | SQLAlchemy Scheme | Description |
|--------|------|-------------------|-------------|
| **mysqlclient** | Sync (C extension) | `mysql+mysqldb://` | libmysqlclient-based, fastest sync driver |
| **PyMySQL** | Sync (Pure Python) | `mysql+pymysql://` | Pure Python, easy installation |
| **aiomysql** | Async (asyncio) | `mysql+aiomysql://` | PyMySQL-based async |
| **asyncmy** | Async (asyncio) | `mysql+asyncmy://` | Cython-based, faster than aiomysql |

## Quick Start

### 1. Installation

```bash
# Install uv (if not installed)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone the project
git clone https://github.com/hail-kang/sqlalchemy-mysql-driver-comparison.git
cd sqlalchemy-mysql-driver-comparison

# Install dependencies
make install
# or
uv sync
```

### 2. Start MySQL

```bash
# Start MySQL with Docker Compose
make mysql
# or
docker-compose up -d mysql
```

### 3. Configure Environment

```bash
cp .env.example .env
# Edit .env if needed
```

### 4. Seed Test Data

```bash
make seed
# or
uv run python -m benchmark.seed seed --users 1000 --events 10000 --drop
```

### 5. Run Benchmarks

```bash
# Quick test
make benchmark-quick

# Standard test
make benchmark

# Thorough test
make benchmark-thorough

# Latency/slow query test (NEW)
make benchmark-latency
```

### 6. View Results

```bash
make report
# Results saved to results/ directory and RESULTS.md
```

## CLI Commands

### Running Benchmarks

```bash
# Benchmark all drivers
uv run benchmark run

# Test specific drivers
uv run benchmark run -d mysqlclient -d aiomysql

# Select preset (quick, standard, thorough)
uv run benchmark run --preset quick

# Include/exclude executor tests
uv run benchmark run --include-executor
uv run benchmark run --no-executor

# Adjust iterations
uv run benchmark run --iterations 50
```

### Latency Benchmarks (Slow Query Simulation)

```bash
# Run with default settings
uv run benchmark latency

# Custom delays and concurrency
uv run benchmark latency --delay 0.1 --delay 0.5 -c 50 -c 100

# Test pool exhaustion with different pool sizes
uv run benchmark latency --pool-size 10 --pool-size 50 -c 100
```

### Connection Verification

```bash
# Verify all driver connections
uv run benchmark verify

# Verify specific driver
uv run benchmark verify -d mysqlclient

# List available drivers
uv run benchmark list-drivers
```

### Data Management

```bash
# Seed test data
uv run python -m benchmark.seed seed --users 1000 --posts 5 --events 10000

# Seed large dataset
uv run python -m benchmark.seed seed --users 10000 --posts 10 --events 100000 --drop

# Clear data
uv run python -m benchmark.seed clear --yes

# View statistics
uv run python -m benchmark.seed stats
```

### Result Analysis

```bash
# Analyze results and generate report
uv run python -m benchmark.report analyze

# Generate markdown report
uv run python -m benchmark.report analyze --output RESULTS.md

# Compare two runs
uv run python -m benchmark.report compare <run_id_1> <run_id_2>
```

## Makefile Commands

```bash
make help              # Show help
make install           # Install dependencies
make mysql             # Start MySQL container
make mysql-stop        # Stop MySQL container
make seed              # Seed test data (1K users)
make seed-large        # Seed large dataset (10K users)
make verify            # Verify driver connections
make benchmark         # Run standard benchmark
make benchmark-quick   # Run quick benchmark
make benchmark-thorough # Run thorough benchmark
make benchmark-latency # Run latency/slow query benchmark
make report            # Generate result report
make lint              # Run linter (ruff)
make format            # Format code (ruff)
make typecheck         # Run type checker (pyright)
make check             # Run all checks
make clean             # Clean cache and result files
```

## Benchmark Scenarios

### 1. Simple (Basic Queries)
- `SELECT 1` - Connection overhead measurement
- Single row SELECT (PK lookup)
- Multi-row SELECT (100, 1000, 10000 rows)
- Filtered queries
- Aggregation queries

### 2. Concurrent (Concurrency)
- Throughput by concurrent connection count (1, 10, 50, 100, 200)
- **Key test**: mysqlclient + ThreadPoolExecutor vs native async

### 3. Transaction
- Single INSERT
- Batch INSERT (10, 100, 1000 rows)
- UPDATE operations
- Complex transactions

### 4. Workload (Real-world Simulation)
- Read-heavy (80R/20W)
- Balanced (50R/50W)
- Write-heavy (20R/80W)

### 5. Latency (Slow Query Simulation) - NEW
- Simulated slow queries using MySQL `SLEEP()`
- Pool exhaustion scenarios
- High concurrency with slow queries
- Comparison of executor vs native async under load

## Project Structure

```
sqlalchemy-mysql-driver-comparison/
├── pyproject.toml              # Project config and dependencies
├── Makefile                    # Convenience commands
├── docker-compose.yml          # MySQL container config
├── .env.example                # Environment variable template
├── README.md                   # This file
├── RESULTS.md                  # Benchmark results and analysis
├── docs/                       # Additional documentation
├── docker/
│   └── mysql/
│       ├── init.sql            # Initial schema
│       ├── my.cnf              # MySQL config
│       └── my-perf.cnf         # Performance analysis config
├── src/benchmark/
│   ├── __init__.py
│   ├── config.py               # Config (drivers, DB, benchmark)
│   ├── database.py             # DB connection factory (includes run_in_executor)
│   ├── models.py               # SQLAlchemy models
│   ├── seed.py                 # Data seeding utility
│   ├── run.py                  # Benchmark CLI
│   ├── report.py               # Result analysis CLI
│   ├── scenarios/
│   │   ├── base.py             # Base classes, Timer, BenchmarkResult
│   │   ├── simple.py           # Simple query scenarios
│   │   ├── concurrent.py       # Concurrency tests
│   │   ├── transaction.py      # Transaction tests
│   │   ├── workload.py         # Real workload simulation
│   │   └── latency.py          # Slow query simulation (NEW)
│   └── runners/
│       ├── sync_runner.py      # Sync driver runner
│       ├── async_runner.py     # Async + executor runner
│       └── latency_runner.py   # Latency benchmark runner (NEW)
├── results/                    # Benchmark results (JSON)
└── tests/
```

## Key Comparison Code

### run_in_executor Pattern

```python
# src/benchmark/scenarios/concurrent.py

async def run_sync_in_executor(
    self,
    session_maker,
    query_func: Callable,
    concurrency: int,
    iterations_per_worker: int,
    executor_pool_size: int = 10,
) -> BenchmarkResult:
    """
    Run sync driver queries via run_in_executor.

    THIS IS THE KEY TEST: Does mysqlclient + run_in_executor
    outperform native async drivers?
    """
    executor = ThreadPoolExecutor(max_workers=executor_pool_size)
    loop = asyncio.get_event_loop()

    def sync_query() -> float:
        with Timer() as t:
            session = session_maker()
            try:
                query_func(session)
                session.commit()
            finally:
                session.close()
        return t.elapsed_ms

    async def worker(worker_id: int) -> list[float]:
        worker_times = []
        for _ in range(iterations_per_worker):
            elapsed = await loop.run_in_executor(executor, sync_query)
            worker_times.append(elapsed)
        return worker_times

    # Run all workers concurrently
    results = await asyncio.gather(*[worker(i) for i in range(concurrency)])
    # ...
```

## Key Findings

### When mysqlclient + executor wins

1. **C Extension Efficiency**
   - Native bindings based on libmysqlclient
   - I/O performed with Python GIL released

2. **Event Loop Overhead Avoidance**
   - No asyncio scheduling cost
   - No coroutine context switching

3. **Optimized Protocol Implementation**
   - Decades of optimization in official libmysqlclient
   - More efficient than pure Python implementations

### When async drivers win

1. **Very high concurrency** (hundreds or more)
2. **Slow queries** (high network latency environments)
3. **I/O-bound workloads**
4. **Pool exhaustion scenarios** (concurrent requests exceed thread pool size)

## References

- [SQLAlchemy Async Documentation](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- [mysqlclient GitHub](https://github.com/PyMySQL/mysqlclient)
- [aiomysql GitHub](https://github.com/aio-libs/aiomysql)
- [asyncmy GitHub](https://github.com/long2ice/asyncmy)
- [Python GIL and Threading](https://docs.python.org/3/glossary.html#term-global-interpreter-lock)

## License

MIT License - See [LICENSE](LICENSE) file for details.
