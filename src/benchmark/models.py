"""SQLAlchemy models for benchmark testing."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class BenchmarkUser(Base):
    """User table for benchmark testing."""

    __tablename__ = "benchmark_users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")
    score: Mapped[int] = mapped_column(Integer, default=0)
    balance: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_users_status", "status"),
        Index("idx_users_score", "score"),
        Index("idx_users_created", "created_at"),
    )


class BenchmarkPost(Base):
    """Post table for benchmark testing - larger data."""

    __tablename__ = "benchmark_posts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="published")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_posts_user_status", "user_id", "status"),
        Index("idx_posts_created", "created_at"),
    )


class BenchmarkEvent(Base):
    """Event table for high-volume insert testing."""

    __tablename__ = "benchmark_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    data: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_events_type_time", "event_type", "timestamp"),)


class BenchmarkResult(Base):
    """Store benchmark results for analysis."""

    __tablename__ = "benchmark_results"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    driver: Mapped[str] = mapped_column(String(50), nullable=False)
    scenario: Mapped[str] = mapped_column(String(100), nullable=False)
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    concurrency: Mapped[int] = mapped_column(Integer, default=1)
    iterations: Mapped[int] = mapped_column(Integer, nullable=False)
    total_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    avg_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    min_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    max_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p50_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p99_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    throughput: Mapped[float] = mapped_column(Float, nullable=False)  # ops/sec
    errors: Mapped[int] = mapped_column(Integer, default=0)
    params: Mapped[str | None] = mapped_column(Text)  # JSON string
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_results_run_driver", "run_id", "driver"),
        Index("idx_results_scenario", "scenario", "operation"),
    )


# SQL for creating tables (for drivers that need raw SQL)
CREATE_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS benchmark_users (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(255) NOT NULL,
    full_name VARCHAR(255),
    status VARCHAR(20) DEFAULT 'active',
    score INT DEFAULT 0,
    balance FLOAT DEFAULT 0.0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_users_status (status),
    INDEX idx_users_score (score),
    INDEX idx_users_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS benchmark_posts (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT NOT NULL,
    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL,
    view_count INT DEFAULT 0,
    like_count INT DEFAULT 0,
    status VARCHAR(20) DEFAULT 'published',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_posts_user_id (user_id),
    INDEX idx_posts_user_status (user_id, status),
    INDEX idx_posts_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS benchmark_events (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_type VARCHAR(50) NOT NULL,
    source VARCHAR(100) NOT NULL,
    data TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_events_type_time (event_type, timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS benchmark_results (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id VARCHAR(50) NOT NULL,
    driver VARCHAR(50) NOT NULL,
    scenario VARCHAR(100) NOT NULL,
    operation VARCHAR(100) NOT NULL,
    concurrency INT DEFAULT 1,
    iterations INT NOT NULL,
    total_time_ms FLOAT NOT NULL,
    avg_time_ms FLOAT NOT NULL,
    min_time_ms FLOAT NOT NULL,
    max_time_ms FLOAT NOT NULL,
    p50_time_ms FLOAT NOT NULL,
    p95_time_ms FLOAT NOT NULL,
    p99_time_ms FLOAT NOT NULL,
    throughput FLOAT NOT NULL,
    errors INT DEFAULT 0,
    params TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_results_run_driver (run_id, driver),
    INDEX idx_results_scenario (scenario, operation)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""


def create_all_tables(engine) -> None:
    """Create all benchmark tables."""
    Base.metadata.create_all(engine)


async def create_all_tables_async(engine) -> None:
    """Create all benchmark tables asynchronously."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def drop_all_tables(engine) -> None:
    """Drop all benchmark tables."""
    Base.metadata.drop_all(engine)


async def drop_all_tables_async(engine) -> None:
    """Drop all benchmark tables asynchronously."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
