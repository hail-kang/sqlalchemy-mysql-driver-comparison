"""Database connection factory for all MySQL drivers."""

import asyncio
from collections.abc import AsyncGenerator, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from .config import DatabaseConfig, DriverType


class DatabaseFactory:
    """Factory for creating database connections with different drivers."""

    def __init__(self, config: DatabaseConfig | None = None):
        self.config = config or DatabaseConfig.from_env()
        self._sync_engines: dict[DriverType, Engine] = {}
        self._async_engines: dict[DriverType, AsyncEngine] = {}
        self._sync_session_makers: dict[DriverType, sessionmaker[Session]] = {}
        self._async_session_makers: dict[DriverType, async_sessionmaker[AsyncSession]] = {}

        # Thread pool for run_in_executor usage
        self._executor: ThreadPoolExecutor | None = None

    def get_executor(self, pool_size: int = 10) -> ThreadPoolExecutor:
        """Get or create thread pool executor."""
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=pool_size)
        return self._executor

    def get_sync_engine(self, driver: DriverType) -> Engine:
        """Get or create sync SQLAlchemy engine."""
        if driver.is_async:
            raise ValueError(f"{driver} is an async driver, use get_async_engine()")

        if driver not in self._sync_engines:
            self._sync_engines[driver] = create_engine(
                self.config.get_url(driver),
                poolclass=QueuePool,
                pool_size=self.config.pool_size,
                max_overflow=self.config.max_overflow,
                pool_timeout=self.config.pool_timeout,
                pool_recycle=self.config.pool_recycle,
                pool_pre_ping=True,
                echo=False,
            )
        return self._sync_engines[driver]

    def get_async_engine(self, driver: DriverType) -> AsyncEngine:
        """Get or create async SQLAlchemy engine."""
        if not driver.is_async:
            raise ValueError(f"{driver} is a sync driver, use get_sync_engine()")

        if driver not in self._async_engines:
            self._async_engines[driver] = create_async_engine(
                self.config.get_url(driver),
                pool_size=self.config.pool_size,
                max_overflow=self.config.max_overflow,
                pool_timeout=self.config.pool_timeout,
                pool_recycle=self.config.pool_recycle,
                pool_pre_ping=True,
                echo=False,
            )
        return self._async_engines[driver]

    def get_sync_session_maker(self, driver: DriverType) -> sessionmaker[Session]:
        """Get session maker for sync driver."""
        if driver not in self._sync_session_makers:
            engine = self.get_sync_engine(driver)
            self._sync_session_makers[driver] = sessionmaker(
                bind=engine,
                expire_on_commit=False,
            )
        return self._sync_session_makers[driver]

    def get_async_session_maker(self, driver: DriverType) -> async_sessionmaker[AsyncSession]:
        """Get session maker for async driver."""
        if driver not in self._async_session_makers:
            engine = self.get_async_engine(driver)
            self._async_session_makers[driver] = async_sessionmaker(
                bind=engine,
                expire_on_commit=False,
                class_=AsyncSession,
            )
        return self._async_session_makers[driver]

    @contextmanager
    def sync_session(self, driver: DriverType) -> Generator[Session, None, None]:
        """Context manager for sync sessions."""
        session_maker = self.get_sync_session_maker(driver)
        session = session_maker()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @asynccontextmanager
    async def async_session(self, driver: DriverType) -> AsyncGenerator[AsyncSession, None]:
        """Context manager for async sessions."""
        session_maker = self.get_async_session_maker(driver)
        session = session_maker()
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

    async def run_sync_in_executor(
        self,
        driver: DriverType,
        func,
        *args,
        pool_size: int = 10,
        **kwargs,
    ):
        """
        Run sync driver operation in executor for async context.

        This is the key function to test whether using sync mysqlclient
        with run_in_executor is faster than native async drivers.
        """
        if driver.is_async:
            raise ValueError(f"{driver} is async, no need for executor")

        executor = self.get_executor(pool_size)
        loop = asyncio.get_event_loop()

        def _run():
            with self.sync_session(driver) as session:
                return func(session, *args, **kwargs)

        return await loop.run_in_executor(executor, _run)

    def verify_connection(self, driver: DriverType) -> bool:
        """Verify database connection works (sync context only)."""
        try:
            if driver.is_async:
                # For async drivers, create a new event loop if needed
                try:
                    asyncio.get_running_loop()
                    # If we're in a running loop, we can't use asyncio.run
                    # Return True and let the actual operation verify
                    # This is a workaround for verification in async context
                    raise RuntimeError("Running in async context")
                except RuntimeError:
                    # No running loop, safe to use asyncio.run
                    async def _check() -> bool:
                        async with self.async_session(driver) as session:
                            result = await session.execute(text("SELECT 1"))
                            return result.scalar() == 1

                    return asyncio.run(_check())
            else:
                with self.sync_session(driver) as session:
                    result = session.execute(text("SELECT 1"))
                    return result.scalar() == 1
        except Exception as e:
            print(f"Connection failed for {driver}: {e}")
            return False

    async def verify_connection_async(self, driver: DriverType) -> bool:
        """Verify database connection works (async context)."""
        try:
            if driver.is_async:
                async with self.async_session(driver) as session:
                    result = await session.execute(text("SELECT 1"))
                    return result.scalar() == 1
            else:
                # For sync drivers in async context, run in executor
                loop = asyncio.get_event_loop()
                executor = self.get_executor()

                def _check() -> bool:
                    with self.sync_session(driver) as session:
                        result = session.execute(text("SELECT 1"))
                        return result.scalar() == 1

                return await loop.run_in_executor(executor, _check)
        except Exception as e:
            print(f"Connection failed for {driver}: {e}")
            return False

    async def close_all(self) -> None:
        """Close all engines and connections."""
        # Close async engines
        for engine in self._async_engines.values():
            await engine.dispose()
        self._async_engines.clear()
        self._async_session_makers.clear()

        # Close sync engines
        for engine in self._sync_engines.values():
            engine.dispose()
        self._sync_engines.clear()
        self._sync_session_makers.clear()

        # Shutdown executor
        if self._executor:
            self._executor.shutdown(wait=True)
            self._executor = None

    def close_all_sync(self) -> None:
        """Synchronous version of close_all."""
        asyncio.run(self.close_all())


# Global factory instance
_factory: DatabaseFactory | None = None


def get_factory(config: DatabaseConfig | None = None) -> DatabaseFactory:
    """Get or create global factory instance."""
    global _factory
    if _factory is None:
        _factory = DatabaseFactory(config)
    return _factory
