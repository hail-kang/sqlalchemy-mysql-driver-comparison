"""Transaction benchmark scenarios."""

import random
import string
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..models import BenchmarkEvent, BenchmarkPost, BenchmarkUser
from .base import BaseScenario


def generate_random_string(length: int = 10) -> str:
    """Generate random string for test data."""
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_user_data() -> dict:
    """Generate random user data."""
    username = f"user_{generate_random_string(8)}"
    return {
        "username": username,
        "email": f"{username}@example.com",
        "full_name": f"Test User {generate_random_string(5)}",
        "status": random.choice(["active", "inactive", "pending"]),
        "score": random.randint(0, 1000),
        "balance": round(random.uniform(0, 10000), 2),
    }


def generate_event_data() -> dict:
    """Generate random event data."""
    return {
        "event_type": random.choice(["click", "view", "purchase", "login", "logout"]),
        "source": random.choice(["web", "mobile", "api"]),
        "data": f'{{"action": "{generate_random_string(10)}", "value": {random.randint(1, 100)}}}',
    }


class TransactionScenario(BaseScenario):
    """
    Transaction and write operation benchmarks.

    Tests:
    - Single INSERT
    - Batch INSERT
    - UPDATE operations
    - DELETE operations
    - Complex transactions
    """

    name = "transaction"
    description = "Transaction and write operation performance tests"

    def __init__(self, batch_sizes: list[int] | None = None):
        super().__init__()
        self.batch_sizes = batch_sizes or [10, 100, 1000]

    # ==================== SYNC OPERATIONS ====================

    def insert_single_user_sync(self, session: Session) -> BenchmarkUser:
        """Insert a single user."""
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        session.flush()
        return user

    def insert_batch_users_sync(self, session: Session, count: int = 100) -> list[BenchmarkUser]:
        """Insert multiple users in a batch."""
        users = [BenchmarkUser(**generate_user_data()) for _ in range(count)]
        session.add_all(users)
        session.flush()
        return users

    def insert_batch_events_sync(self, session: Session, count: int = 100) -> list[BenchmarkEvent]:
        """Insert multiple events in a batch (high-volume scenario)."""
        events = [BenchmarkEvent(**generate_event_data()) for _ in range(count)]
        session.add_all(events)
        session.flush()
        return events

    def update_user_score_sync(self, session: Session, user_id: int = 1, delta: int = 10) -> int:
        """Update a user's score."""
        stmt = (
            update(BenchmarkUser)
            .where(BenchmarkUser.id == user_id)
            .values(score=BenchmarkUser.score + delta)
        )
        result = session.execute(stmt)
        session.flush()
        return result.rowcount

    def update_batch_users_sync(
        self, session: Session, status: str = "active", new_status: str = "updated"
    ) -> int:
        """Update multiple users by condition."""
        stmt = update(BenchmarkUser).where(BenchmarkUser.status == status).values(status=new_status)
        result = session.execute(stmt)
        session.flush()
        return result.rowcount

    def delete_events_sync(self, session: Session, event_type: str = "click") -> int:
        """Delete events by type."""
        stmt = delete(BenchmarkEvent).where(BenchmarkEvent.event_type == event_type)
        result = session.execute(stmt)
        session.flush()
        return result.rowcount

    def complex_transaction_sync(self, session: Session) -> dict[str, Any]:
        """
        Complex transaction with multiple operations.

        Simulates a real-world scenario:
        1. Create a user
        2. Create posts for the user
        3. Update user stats
        4. Log events
        """
        # Create user
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        session.flush()

        # Create posts
        posts = []
        for i in range(3):
            post = BenchmarkPost(
                user_id=user.id,
                title=f"Post {i + 1} by {user.username}",
                content=f"Content for post {i + 1}. " * 10,
                status="published",
            )
            posts.append(post)
        session.add_all(posts)
        session.flush()

        # Update user score
        user.score += 50

        # Log events
        events = [
            BenchmarkEvent(
                event_type="user_created", source="api", data=f'{{"user_id": {user.id}}}'
            ),
            BenchmarkEvent(event_type="posts_created", source="api", data='{"count": 3}'),
        ]
        session.add_all(events)
        session.flush()

        return {
            "user_id": user.id,
            "posts_created": len(posts),
            "events_logged": len(events),
        }

    # ==================== ASYNC OPERATIONS ====================

    async def insert_single_user_async(self, session: AsyncSession) -> BenchmarkUser:
        """Insert a single user."""
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        await session.flush()
        return user

    async def insert_batch_users_async(
        self, session: AsyncSession, count: int = 100
    ) -> list[BenchmarkUser]:
        """Insert multiple users in a batch."""
        users = [BenchmarkUser(**generate_user_data()) for _ in range(count)]
        session.add_all(users)
        await session.flush()
        return users

    async def insert_batch_events_async(
        self, session: AsyncSession, count: int = 100
    ) -> list[BenchmarkEvent]:
        """Insert multiple events in a batch (high-volume scenario)."""
        events = [BenchmarkEvent(**generate_event_data()) for _ in range(count)]
        session.add_all(events)
        await session.flush()
        return events

    async def update_user_score_async(
        self, session: AsyncSession, user_id: int = 1, delta: int = 10
    ) -> int:
        """Update a user's score."""
        stmt = (
            update(BenchmarkUser)
            .where(BenchmarkUser.id == user_id)
            .values(score=BenchmarkUser.score + delta)
        )
        result = await session.execute(stmt)
        await session.flush()
        return result.rowcount

    async def update_batch_users_async(
        self, session: AsyncSession, status: str = "active", new_status: str = "updated"
    ) -> int:
        """Update multiple users by condition."""
        stmt = update(BenchmarkUser).where(BenchmarkUser.status == status).values(status=new_status)
        result = await session.execute(stmt)
        await session.flush()
        return result.rowcount

    async def delete_events_async(self, session: AsyncSession, event_type: str = "click") -> int:
        """Delete events by type."""
        stmt = delete(BenchmarkEvent).where(BenchmarkEvent.event_type == event_type)
        result = await session.execute(stmt)
        await session.flush()
        return result.rowcount

    async def complex_transaction_async(self, session: AsyncSession) -> dict[str, Any]:
        """
        Complex transaction with multiple operations (async version).
        """
        # Create user
        user = BenchmarkUser(**generate_user_data())
        session.add(user)
        await session.flush()

        # Create posts
        posts = []
        for i in range(3):
            post = BenchmarkPost(
                user_id=user.id,
                title=f"Post {i + 1} by {user.username}",
                content=f"Content for post {i + 1}. " * 10,
                status="published",
            )
            posts.append(post)
        session.add_all(posts)
        await session.flush()

        # Update user score
        user.score += 50

        # Log events
        events = [
            BenchmarkEvent(
                event_type="user_created", source="api", data=f'{{"user_id": {user.id}}}'
            ),
            BenchmarkEvent(event_type="posts_created", source="api", data='{"count": 3}'),
        ]
        session.add_all(events)
        await session.flush()

        return {
            "user_id": user.id,
            "posts_created": len(posts),
            "events_logged": len(events),
        }

    # ==================== OPERATION DEFINITIONS ====================

    def get_sync_operations(self) -> list[tuple[str, Callable, dict[str, Any]]]:
        """Get sync operations with their parameters."""
        operations = [
            ("insert_single_user", self.insert_single_user_sync, {}),
        ]

        # Add batch inserts for each size
        for size in self.batch_sizes:
            operations.append(
                (f"insert_batch_users_{size}", self.insert_batch_users_sync, {"count": size})
            )
            operations.append(
                (f"insert_batch_events_{size}", self.insert_batch_events_sync, {"count": size})
            )

        operations.extend(
            [
                ("update_user_score", self.update_user_score_sync, {}),
                ("complex_transaction", self.complex_transaction_sync, {}),
            ]
        )

        return operations

    def get_async_operations(self) -> list[tuple[str, Callable, dict[str, Any]]]:
        """Get async operations with their parameters."""
        operations = [
            ("insert_single_user", self.insert_single_user_async, {}),
        ]

        # Add batch inserts for each size
        for size in self.batch_sizes:
            operations.append(
                (f"insert_batch_users_{size}", self.insert_batch_users_async, {"count": size})
            )
            operations.append(
                (f"insert_batch_events_{size}", self.insert_batch_events_async, {"count": size})
            )

        operations.extend(
            [
                ("update_user_score", self.update_user_score_async, {}),
                ("complex_transaction", self.complex_transaction_async, {}),
            ]
        )

        return operations

    def get_operations(self) -> list[tuple[str, Callable]]:
        """Return operations (used by base class)."""
        return [(name, op) for name, op, _ in self.get_sync_operations()]
