# MySQL Driver Performance Benchmark Report

Generated: 2025-12-03

## Executive Summary

This benchmark compares the performance of 4 MySQL drivers used with SQLAlchemy:
- **mysqlclient**: C extension-based synchronous driver (libmysqlclient)
- **PyMySQL**: Pure Python synchronous driver
- **aiomysql**: asyncio-based asynchronous driver (based on PyMySQL)
- **asyncmy**: Cython-based asynchronous driver

### Key Findings

| Scenario | Recommended Driver | Reason |
|----------|-------------------|--------|
| Fast queries (< 10ms) | mysqlclient + executor | Best performance in 83.5% of cases |
| Slow queries + High concurrency | aiomysql / asyncmy | True concurrent I/O without thread pool limits |
| Mixed workload | Depends on situation | See analysis below |

---

## Part 1: Fast Query Benchmarks

### Overall Performance Summary

- **Fastest overall driver**: mysqlclient_executor (avg 3.42ms)
- **Slowest overall driver**: aiomysql (avg 12.04ms)

### Executor vs Async Comparison (Fast Queries)

- Executor faster in **294/352** (83.5%) cases
- Native async faster in **58/352** (16.5%) cases

| Driver | Avg Time (ms) | P95 Time (ms) | Throughput (ops/s) |
|--------|---------------|---------------|-------------------|
| mysqlclient_executor | 3.42 | 5.44 | 718.6 |
| pymysql_executor | 4.31 | 6.68 | 629.4 |
| mysqlclient | 7.04 | 19.46 | 553.9 |
| pymysql | 7.77 | 19.08 | 608.4 |
| asyncmy | 11.53 | 30.71 | 420.9 |
| aiomysql | 12.04 | 31.55 | 394.7 |

---

## Part 2: Slow Query & High Concurrency Benchmarks

### Test Methodology

Uses MySQL `SLEEP()` function to simulate network latency or complex queries.
This test reproduces scenarios that can occur in real production environments:
- Queries involving external API calls
- Large data processing
- Lock waits
- Network delays

### Pool Exhaustion Test Results

**Key Finding**: Fundamental limitation of the `run_in_executor` pattern

| Test Condition | mysqlclient_executor | Native Async | Difference |
|----------------|---------------------|--------------|------------|
| 100ms delay, c=100, pool=10 | **1.12s** (theoretical: 1.0s) | 0.45s | 2.5x slower |
| 100ms delay, c=100, pool=50 | 0.44s | 0.46s | Similar |
| 200ms delay, c=200, pool=20 | **2.13s** (theoretical: 2.0s) | 1.52s | 1.4x slower |

**Analysis**:
- When processing 100 concurrent requests with executor pool=10: split into 10 batches for sequential processing
- Native async: all requests are truly processed in parallel
- During pool exhaustion, total time ≈ `(concurrency / pool_size) × delay_seconds`

### Slow Query Performance Comparison

#### 100ms Delay Queries

| Concurrency | Driver | Avg (ms) | Total Time (s) | Analysis |
|-------------|--------|----------|----------------|----------|
| 10 | asyncmy | 110.8 | 0.34 | Winner |
| 10 | mysqlclient_executor (pool=10) | 116.8 | 0.36 | Similar |
| 50 | mysqlclient_executor (pool=10) | 111.5 | **1.68** | Pool exhaustion |
| 50 | asyncmy | 172.2 | 0.67 | **2.5x faster total** |
| 100 | mysqlclient_executor (pool=10) | 113.1 | **3.45** | Severe pool exhaustion |
| 100 | asyncmy | 302.4 | 1.22 | **2.8x faster total** |

#### 500ms Delay Queries

| Concurrency | Driver | Avg (ms) | Total Time (s) | Analysis |
|-------------|--------|----------|----------------|----------|
| 10 | All drivers | ~513 | ~1.54 | Similar performance |
| 50 | mysqlclient_executor (pool=10) | 511.5 | **7.68** | Pool exhaustion |
| 50 | asyncmy | 785.0 | 3.10 | **2.5x faster total** |
| 100 | mysqlclient_executor (pool=10) | 515.6 | **15.50** | Severe pool exhaustion |
| 100 | asyncmy | 1377.4 | 5.66 | **2.7x faster total** |

---

## Part 3: Trade-off Analysis

### mysqlclient + run_in_executor

#### Advantages

1. **Fast Query Performance**: Best performance for fast queries (83.5% win rate)
2. **C Extension Optimization**: Decades of optimized code in libmysqlclient
3. **GIL Release**: C extension releases GIL during network I/O for true parallelism
4. **Mature & Stable**: The oldest and most stable driver
5. **Lower Memory per Connection**: ~8KB per thread vs ~1-2KB per coroutine (but not significant in practice)

#### Disadvantages

1. **Thread Pool Limitation (Critical)**
   ```
   Actual concurrency = min(concurrent_requests, executor_pool_size)

   Example: pool_size=10, 100 concurrent requests, 100ms query
   - Theoretical completion time: ceil(100/10) × 0.1s = 1.0s
   - Actual measured: 1.12s
   - Native async: 0.45s (2.5x faster)
   ```

2. **Memory Scaling**
   ```
   Thread Memory ≈ pool_size × 8MB (default stack)

   pool_size=100: ~800MB just for thread stacks
   pool_size=500: ~4GB just for thread stacks

   vs Native Async: thousands of coroutines use only a few MB
   ```

3. **Context Switching Overhead**
   - Thread switch cost: ~1-10μs
   - Coroutine switch cost: ~0.1-1μs
   - Accumulated overhead at high concurrency

4. **Pool Size Tuning Complexity**
   ```python
   # Risk of incorrect settings

   # Pool too small: request queuing, increased latency
   executor = ThreadPoolExecutor(max_workers=10)
   # 10x delay with 100 concurrent requests

   # Pool too large: resource waste, OS limits
   executor = ThreadPoolExecutor(max_workers=1000)
   # 8GB RAM usage, context switching explosion
   ```

5. **Deadlock Risk**
   ```python
   # Danger: nested executor calls
   async def handler():
       result1 = await loop.run_in_executor(executor, db_query)
       # Deadlock possible if db_query makes another executor call
   ```

6. **No Connection Pooling Benefit**
   - SQLAlchemy QueuePool and ThreadPoolExecutor operate separately
   - Inefficiency when DB connection count and thread count mismatch

### Native Async (aiomysql/asyncmy)

#### Advantages

1. **True Concurrent I/O**: No thread pool limitation
2. **Memory Efficient**: Low memory usage even with thousands of connections
3. **Consistent Performance**: Gradual performance degradation as concurrency increases
4. **Natural async/await**: Natural integration with FastAPI, aiohttp, etc.
5. **No Pool Exhaustion**: All requests are truly processed in parallel

#### Disadvantages

1. **Event Loop Overhead**: ~10-30% slower for fast queries
2. **Less Mature**: Less production experience compared to mysqlclient
3. **Pure Python/Cython**: Protocol processing overhead compared to C extensions
4. **Debug Complexity**: Difficult async stack traces

---

## Part 4: Decision Framework

### When to Use mysqlclient + run_in_executor

```
✅ Average query response time < 10ms
✅ Concurrent requests < executor_pool_size × 2
✅ Predictable traffic patterns
✅ CPU-bound tasks are the main workload
✅ Migrating existing synchronous codebase
```

### When to Use Native Async (aiomysql/asyncmy)

```
✅ Slow queries are frequent (> 50ms)
✅ High concurrency requirements (> 100 concurrent)
✅ Potential for traffic spikes
✅ Transactions involving external API calls
✅ Pure async codebase (FastAPI, aiohttp)
✅ Memory-constrained environments (containers, serverless)
```

### Hybrid Approach

In real production, a hybrid approach can be effective:

```python
# Sync session for fast queries
sync_session = get_sync_session()

# Async session for slow queries or high concurrency
async_session = get_async_session()

async def get_user_with_analytics(user_id: int):
    # Fast query: use executor
    user = await run_in_executor(
        lambda: sync_session.get(User, user_id)
    )

    # Slow analytics query: use native async
    analytics = await async_session.execute(
        expensive_analytics_query(user_id)
    )

    return user, analytics
```

---

## Part 5: Recommendations

### For Most Web Applications

**Recommended: asyncmy (or aiomysql)**

Reasons:
1. Web applications are mostly I/O-bound
2. Robust against traffic spikes
3. A single slow query doesn't affect the entire system
4. Natural integration with FastAPI/Starlette

### For High-Performance APIs with Predictable Load

**Recommended: mysqlclient + executor (with appropriate pool size)**

Conditions:
1. Predictable traffic patterns
2. Most queries are fast (< 10ms)
3. Pool size can be set to 1.5-2x expected concurrency

### Pool Size Guidelines

```python
# Empirical formula
optimal_pool_size = min(
    expected_concurrent_requests * 1.5,
    cpu_count * 5,
    available_memory_gb * 100,
    db_max_connections / 2
)

# Example: 8 CPU, 16GB RAM, DB max_conn=200
# expected: 50 concurrent
optimal = min(75, 40, 1600, 100) = 40
```

---

## Appendix: Raw Benchmark Data

### Latency Test Results (2025-12-03)

```
Pool Exhaustion Test: 100ms delay, concurrency=100, pool_size=10
  Executor (pool=10): total=1.12s (theoretical min: 1.00s)
  aiomysql: total=0.45s (theoretical min: 0.10s)
  asyncmy: total=0.45s (theoretical min: 0.10s)

Pool Exhaustion Test: 200ms delay, concurrency=200, pool_size=20
  Executor (pool=20): total=2.13s (theoretical min: 2.00s)
  aiomysql: total=1.52s (theoretical min: 0.20s)
  asyncmy: total=1.52s (theoretical min: 0.20s)

Slow Query (500ms, c=100):
  mysqlclient_executor (pool=10): total=15.50s
  mysqlclient_executor (pool=50): total=5.67s
  aiomysql: total=6.17s
  asyncmy: total=5.66s
```

### Environment

- Python: 3.12
- SQLAlchemy: 2.0+
- MySQL: 8.0 (Docker)
- Machine: macOS (Apple Silicon)
