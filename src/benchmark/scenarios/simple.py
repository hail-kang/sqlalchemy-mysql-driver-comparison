"""Simple query benchmark scenarios."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..models import BenchmarkUser
from .base import BaseScenario


class SimpleQueryScenario(BaseScenario):
    """
    Simple query benchmarks to measure basic driver performance.

    Tests:
    - SELECT 1 (connection overhead)
    - Single row SELECT by PK
    - Multi-row SELECT with various counts
    """

    name = "simple"
    description = "Simple query performance tests"

    def __init__(self, row_counts: list[int] | None = None):
        super().__init__()
        self.row_counts = row_counts or [100, 1000, 10000]

    # ==================== SYNC OPERATIONS ====================

    def select_one_sync(self, session: Session) -> int:
        """SELECT 1 - minimal query to measure connection overhead."""
        result = session.execute(text("SELECT 1"))
        return result.scalar()

    def select_user_by_id_sync(self, session: Session, user_id: int = 1) -> BenchmarkUser | None:
        """Select single user by primary key."""
        stmt = select(BenchmarkUser).where(BenchmarkUser.id == user_id)
        result = session.execute(stmt)
        return result.scalar_one_or_none()

    def select_users_limit_sync(self, session: Session, limit: int = 100) -> list[BenchmarkUser]:
        """Select multiple users with limit."""
        stmt = select(BenchmarkUser).limit(limit)
        result = session.execute(stmt)
        return list(result.scalars().all())

    def select_users_with_filter_sync(
        self, session: Session, status: str = "active", limit: int = 100
    ) -> list[BenchmarkUser]:
        """Select users with WHERE clause."""
        stmt = (
            select(BenchmarkUser)
            .where(BenchmarkUser.status == status)
            .order_by(BenchmarkUser.created_at.desc())
            .limit(limit)
        )
        result = session.execute(stmt)
        return list(result.scalars().all())

    def select_users_with_aggregation_sync(self, session: Session) -> dict[str, Any]:
        """Select with aggregation functions."""
        result = session.execute(
            text("""
                SELECT
                    status,
                    COUNT(*) as count,
                    AVG(score) as avg_score,
                    SUM(balance) as total_balance
                FROM benchmark_users
                GROUP BY status
            """)
        )
        return [dict(row._mapping) for row in result.fetchall()]

    # ==================== ASYNC OPERATIONS ====================

    async def select_one_async(self, session: AsyncSession) -> int:
        """SELECT 1 - minimal query to measure connection overhead."""
        result = await session.execute(text("SELECT 1"))
        return result.scalar()

    async def select_user_by_id_async(
        self, session: AsyncSession, user_id: int = 1
    ) -> BenchmarkUser | None:
        """Select single user by primary key."""
        stmt = select(BenchmarkUser).where(BenchmarkUser.id == user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    async def select_users_limit_async(
        self, session: AsyncSession, limit: int = 100
    ) -> list[BenchmarkUser]:
        """Select multiple users with limit."""
        stmt = select(BenchmarkUser).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def select_users_with_filter_async(
        self, session: AsyncSession, status: str = "active", limit: int = 100
    ) -> list[BenchmarkUser]:
        """Select users with WHERE clause."""
        stmt = (
            select(BenchmarkUser)
            .where(BenchmarkUser.status == status)
            .order_by(BenchmarkUser.created_at.desc())
            .limit(limit)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def select_users_with_aggregation_async(self, session: AsyncSession) -> dict[str, Any]:
        """Select with aggregation functions."""
        result = await session.execute(
            text("""
                SELECT
                    status,
                    COUNT(*) as count,
                    AVG(score) as avg_score,
                    SUM(balance) as total_balance
                FROM benchmark_users
                GROUP BY status
            """)
        )
        return [dict(row._mapping) for row in result.fetchall()]

    # ==================== OPERATION DEFINITIONS ====================

    def get_sync_operations(self) -> list[tuple[str, Callable, dict[str, Any]]]:
        """Get sync operations with their parameters."""
        operations = [
            ("select_1", self.select_one_sync, {}),
            ("select_user_by_id", self.select_user_by_id_sync, {"user_id": 1}),
        ]

        # Add multi-row selects for each row count
        for count in self.row_counts:
            operations.append(
                (f"select_users_{count}", self.select_users_limit_sync, {"limit": count})
            )

        operations.extend(
            [
                ("select_users_filtered", self.select_users_with_filter_sync, {}),
                ("select_aggregation", self.select_users_with_aggregation_sync, {}),
            ]
        )

        return operations

    def get_async_operations(self) -> list[tuple[str, Callable, dict[str, Any]]]:
        """Get async operations with their parameters."""
        operations = [
            ("select_1", self.select_one_async, {}),
            ("select_user_by_id", self.select_user_by_id_async, {"user_id": 1}),
        ]

        # Add multi-row selects for each row count
        for count in self.row_counts:
            operations.append(
                (f"select_users_{count}", self.select_users_limit_async, {"limit": count})
            )

        operations.extend(
            [
                ("select_users_filtered", self.select_users_with_filter_async, {}),
                ("select_aggregation", self.select_users_with_aggregation_async, {}),
            ]
        )

        return operations

    def get_operations(self) -> list[tuple[str, Callable]]:
        """Return operations (used by base class)."""
        return [(name, op) for name, op, _ in self.get_sync_operations()]
