"""Database seeding utility for benchmark tests."""

import random
import string

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

from .config import DatabaseConfig, DriverType
from .database import DatabaseFactory
from .models import (
    BenchmarkEvent,
    BenchmarkPost,
    BenchmarkUser,
    create_all_tables,
    drop_all_tables,
)

app = typer.Typer(help="Database seeding utilities")
console = Console()


def generate_random_string(length: int = 10) -> str:
    """Generate random string."""
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_users(count: int) -> list[dict]:
    """Generate user data."""
    users = []
    statuses = ["active", "inactive", "pending", "suspended"]

    for i in range(count):
        username = f"user_{i}_{generate_random_string(6)}"
        users.append(
            {
                "username": username,
                "email": f"{username}@example.com",
                "full_name": f"Test User {i}",
                "status": random.choice(statuses),
                "score": random.randint(0, 10000),
                "balance": round(random.uniform(0, 100000), 2),
            }
        )

    return users


def generate_posts(user_ids: list[int], posts_per_user: int = 5) -> list[dict]:
    """Generate post data."""
    posts = []
    statuses = ["draft", "published", "archived"]

    for user_id in user_ids:
        for i in range(random.randint(1, posts_per_user)):
            posts.append(
                {
                    "user_id": user_id,
                    "title": f"Post {generate_random_string(20)}",
                    "content": " ".join([generate_random_string(10) for _ in range(50)]),
                    "view_count": random.randint(0, 10000),
                    "like_count": random.randint(0, 1000),
                    "status": random.choice(statuses),
                }
            )

    return posts


def generate_events(count: int) -> list[dict]:
    """Generate event data."""
    events = []
    event_types = ["click", "view", "purchase", "login", "logout", "signup", "error"]
    sources = ["web", "mobile", "api", "batch", "cron"]

    for _ in range(count):
        events.append(
            {
                "event_type": random.choice(event_types),
                "source": random.choice(sources),
                "data": f'{{"action": "{generate_random_string(10)}", "value": {random.randint(1, 1000)}}}',
            }
        )

    return events


@app.command()
def seed(
    users: int = typer.Option(1000, "--users", "-u", help="Number of users to create"),
    posts_per_user: int = typer.Option(5, "--posts", "-p", help="Max posts per user"),
    events: int = typer.Option(10000, "--events", "-e", help="Number of events to create"),
    driver: str = typer.Option("mysqlclient", "--driver", "-d", help="Driver to use for seeding"),
    batch_size: int = typer.Option(100, "--batch", "-b", help="Batch size for inserts"),
    drop_existing: bool = typer.Option(False, "--drop", help="Drop existing tables first"),
) -> None:
    """Seed the database with test data."""
    try:
        driver_type = DriverType(driver)
    except ValueError:
        console.print(f"[red]Invalid driver: {driver}[/red]")
        raise typer.Exit(1)

    if driver_type.is_async:
        console.print("[yellow]Using sync driver for seeding is recommended[/yellow]")
        console.print("[yellow]Switching to mysqlclient...[/yellow]")
        driver_type = DriverType.MYSQLCLIENT

    db_config = DatabaseConfig.from_env()
    factory = DatabaseFactory(db_config)

    engine = factory.get_sync_engine(driver_type)

    # Drop tables if requested
    if drop_existing:
        console.print("[yellow]Dropping existing tables...[/yellow]")
        drop_all_tables(engine)

    # Create tables
    console.print("[cyan]Creating tables...[/cyan]")
    create_all_tables(engine)

    session_maker = factory.get_sync_session_maker(driver_type)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        # Seed users
        task = progress.add_task("[cyan]Seeding users...", total=users)
        user_data = generate_users(users)
        user_ids = []

        for i in range(0, len(user_data), batch_size):
            batch = user_data[i : i + batch_size]
            session = session_maker()
            try:
                for data in batch:
                    user = BenchmarkUser(**data)
                    session.add(user)
                session.commit()

                # Get created user IDs
                for user in (
                    session.query(BenchmarkUser)
                    .filter(BenchmarkUser.username.in_([d["username"] for d in batch]))
                    .all()
                ):
                    user_ids.append(user.id)

                progress.advance(task, len(batch))
            except Exception as e:
                session.rollback()
                console.print(f"[red]Error seeding users: {e}[/red]")
            finally:
                session.close()

        # Seed posts
        if user_ids:
            post_data = generate_posts(user_ids, posts_per_user)
            task = progress.add_task("[cyan]Seeding posts...", total=len(post_data))

            for i in range(0, len(post_data), batch_size):
                batch = post_data[i : i + batch_size]
                session = session_maker()
                try:
                    for data in batch:
                        post = BenchmarkPost(**data)
                        session.add(post)
                    session.commit()
                    progress.advance(task, len(batch))
                except Exception as e:
                    session.rollback()
                    console.print(f"[red]Error seeding posts: {e}[/red]")
                finally:
                    session.close()

        # Seed events
        task = progress.add_task("[cyan]Seeding events...", total=events)
        event_data = generate_events(events)

        for i in range(0, len(event_data), batch_size):
            batch = event_data[i : i + batch_size]
            session = session_maker()
            try:
                for data in batch:
                    event = BenchmarkEvent(**data)
                    session.add(event)
                session.commit()
                progress.advance(task, len(batch))
            except Exception as e:
                session.rollback()
                console.print(f"[red]Error seeding events: {e}[/red]")
            finally:
                session.close()

    # Print summary
    session = session_maker()
    try:
        user_count = session.query(BenchmarkUser).count()
        post_count = session.query(BenchmarkPost).count()
        event_count = session.query(BenchmarkEvent).count()

        console.print("\n[bold green]Seeding complete![/bold green]")
        console.print(f"  Users: {user_count:,}")
        console.print(f"  Posts: {post_count:,}")
        console.print(f"  Events: {event_count:,}")
    finally:
        session.close()

    factory.close_all_sync()


@app.command()
def clear(
    driver: str = typer.Option("mysqlclient", "--driver", "-d", help="Driver to use"),
    confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Clear all benchmark data from the database."""
    if not confirm:
        confirm = typer.confirm("Are you sure you want to delete all benchmark data?")
        if not confirm:
            raise typer.Abort()

    try:
        driver_type = DriverType(driver)
        if driver_type.is_async:
            driver_type = DriverType.MYSQLCLIENT
    except ValueError:
        driver_type = DriverType.MYSQLCLIENT

    db_config = DatabaseConfig.from_env()
    factory = DatabaseFactory(db_config)

    session_maker = factory.get_sync_session_maker(driver_type)

    session = session_maker()
    try:
        # Delete in order to respect foreign key constraints
        event_count = session.query(BenchmarkEvent).delete()
        post_count = session.query(BenchmarkPost).delete()
        user_count = session.query(BenchmarkUser).delete()
        session.commit()

        console.print("[green]Data cleared![/green]")
        console.print(f"  Users deleted: {user_count:,}")
        console.print(f"  Posts deleted: {post_count:,}")
        console.print(f"  Events deleted: {event_count:,}")
    except Exception as e:
        session.rollback()
        console.print(f"[red]Error clearing data: {e}[/red]")
    finally:
        session.close()

    factory.close_all_sync()


@app.command()
def stats(
    driver: str = typer.Option("mysqlclient", "--driver", "-d", help="Driver to use"),
) -> None:
    """Show database statistics."""
    try:
        driver_type = DriverType(driver)
        if driver_type.is_async:
            driver_type = DriverType.MYSQLCLIENT
    except ValueError:
        driver_type = DriverType.MYSQLCLIENT

    db_config = DatabaseConfig.from_env()
    factory = DatabaseFactory(db_config)

    session_maker = factory.get_sync_session_maker(driver_type)

    session = session_maker()
    try:
        from sqlalchemy import text

        # Table counts
        user_count = session.query(BenchmarkUser).count()
        post_count = session.query(BenchmarkPost).count()
        event_count = session.query(BenchmarkEvent).count()

        console.print("\n[bold]Database Statistics[/bold]")
        console.print(f"  Users: {user_count:,}")
        console.print(f"  Posts: {post_count:,}")
        console.print(f"  Events: {event_count:,}")

        # User status distribution
        console.print("\n[bold]User Status Distribution[/bold]")
        result = session.execute(
            text("SELECT status, COUNT(*) as count FROM benchmark_users GROUP BY status")
        )
        for row in result:
            console.print(f"  {row.status}: {row.count:,}")

        # Event type distribution
        console.print("\n[bold]Event Type Distribution[/bold]")
        result = session.execute(
            text(
                "SELECT event_type, COUNT(*) as count FROM benchmark_events GROUP BY event_type ORDER BY count DESC LIMIT 10"
            )
        )
        for row in result:
            console.print(f"  {row.event_type}: {row.count:,}")

    except Exception as e:
        console.print(f"[red]Error getting stats: {e}[/red]")
    finally:
        session.close()

    factory.close_all_sync()


def main():
    """Entry point for seed CLI."""
    app()


if __name__ == "__main__":
    main()
