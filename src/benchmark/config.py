"""Configuration management for benchmark."""

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


class DriverType(str, Enum):
    """Supported MySQL drivers."""

    MYSQLCLIENT = "mysqlclient"  # 동기 - C 확장
    PYMYSQL = "pymysql"  # 동기 - 순수 Python
    AIOMYSQL = "aiomysql"  # 비동기 - asyncio
    ASYNCMY = "asyncmy"  # 비동기 - Cython 기반

    @property
    def is_async(self) -> bool:
        """Check if driver is async."""
        return self in (DriverType.AIOMYSQL, DriverType.ASYNCMY)

    @property
    def sqlalchemy_scheme(self) -> str:
        """Get SQLAlchemy connection scheme."""
        schemes = {
            DriverType.MYSQLCLIENT: "mysql+mysqldb",
            DriverType.PYMYSQL: "mysql+pymysql",
            DriverType.AIOMYSQL: "mysql+aiomysql",
            DriverType.ASYNCMY: "mysql+asyncmy",
        }
        return schemes[self]


@dataclass
class DatabaseConfig:
    """Database connection configuration."""

    host: str = "localhost"
    port: int = 3306
    user: str = "root"
    password: str = "root"
    database: str = "benchmark"

    # Connection pool settings
    pool_size: int = 10
    max_overflow: int = 20
    pool_timeout: int = 30
    pool_recycle: int = 3600

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        """Create config from environment variables."""
        load_dotenv()
        return cls(
            host=os.getenv("MYSQL_HOST", "localhost"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            user=os.getenv("MYSQL_USER", "root"),
            password=os.getenv("MYSQL_PASSWORD", "root"),
            database=os.getenv("MYSQL_DATABASE", "benchmark"),
            pool_size=int(os.getenv("POOL_SIZE", "10")),
            max_overflow=int(os.getenv("MAX_OVERFLOW", "20")),
        )

    def get_url(self, driver: DriverType) -> str:
        """Get SQLAlchemy connection URL for specific driver."""
        return (
            f"{driver.sqlalchemy_scheme}://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )


@dataclass
class BenchmarkConfig:
    """Benchmark execution configuration."""

    # Test iterations
    warmup_iterations: int = 5
    benchmark_iterations: int = 100

    # Concurrency settings
    concurrency_levels: list[int] = field(default_factory=lambda: [1, 10, 50, 100, 200])

    # Data sizes for multi-row tests
    row_counts: list[int] = field(default_factory=lambda: [100, 1000, 10000])

    # Batch sizes for insert tests
    batch_sizes: list[int] = field(default_factory=lambda: [10, 100, 1000])

    # Workload mix ratios (read_ratio, write_ratio)
    workload_mixes: list[tuple[float, float]] = field(
        default_factory=lambda: [(0.8, 0.2), (0.5, 0.5), (0.2, 0.8)]
    )

    # run_in_executor thread pool size for sync drivers in async context
    executor_pool_size: int = 10

    # Output settings
    output_dir: Path = field(default_factory=lambda: Path("results"))
    save_raw_data: bool = True

    def __post_init__(self) -> None:
        """Ensure output directory exists."""
        self.output_dir.mkdir(parents=True, exist_ok=True)


@dataclass
class ScenarioConfig:
    """Individual scenario configuration."""

    name: str
    enabled: bool = True
    iterations: int = 100
    params: dict[str, Any] = field(default_factory=dict)


# Default configurations
DEFAULT_DB_CONFIG = DatabaseConfig.from_env()
DEFAULT_BENCHMARK_CONFIG = BenchmarkConfig()

# Scenario presets
SCENARIO_PRESETS = {
    "quick": BenchmarkConfig(
        warmup_iterations=2,
        benchmark_iterations=20,
        concurrency_levels=[1, 10, 50],
        row_counts=[100, 1000],
        batch_sizes=[10, 100],
    ),
    "standard": DEFAULT_BENCHMARK_CONFIG,
    "thorough": BenchmarkConfig(
        warmup_iterations=10,
        benchmark_iterations=500,
        concurrency_levels=[1, 10, 50, 100, 200, 500],
        row_counts=[100, 1000, 10000, 50000],
        batch_sizes=[10, 100, 1000, 5000],
    ),
}
