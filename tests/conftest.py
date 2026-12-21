"""Test fixtures.

Each test run creates its own database (`test_<pid>`) on the same Postgres server
as DATABASE_URL, runs `alembic upgrade head` against it and drops it when done.
The dev/prod database is NEVER touched.
"""
import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import asyncpg
import httpx
import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent


def _admin_dsn(base_url: str) -> str:
    return (
        make_url(base_url)
        .set(drivername="postgresql", database="postgres")
        .render_as_string(hide_password=False)
    )


async def _admin(dsn: str, sql: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[str]:
    # Read the original URL (env or .env) BEFORE overriding DATABASE_URL.
    from core.settings import Settings

    base_url = Settings().database_url
    name = f"test_{os.getpid()}"
    assert name.startswith("test_")  # safety guard: only ever drop test_* databases
    test_url = make_url(base_url).set(database=name).render_as_string(hide_password=False)
    dsn = _admin_dsn(base_url)

    asyncio.run(_admin(dsn, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    asyncio.run(_admin(dsn, f'CREATE DATABASE "{name}"'))
    try:
        env = {**os.environ, "DATABASE_URL": test_url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT, env=env, check=True, capture_output=True,
        )

        # The app reads its settings at import time => override env, then clear caches.
        os.environ["DATABASE_URL"] = test_url
        os.environ["ENV"] = "dev"
        os.environ["LOG_LEVEL"] = "WARNING"
        from core.database import get_database
        from core.settings import get_settings

        get_settings.cache_clear()
        get_database.cache_clear()
        yield test_url
    finally:
        asyncio.run(_admin(dsn, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest_asyncio.fixture(scope="session")
async def client(test_database: str) -> AsyncIterator[httpx.AsyncClient]:
    import main

    async with main.app.router.lifespan_context(main.app):
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


@pytest_asyncio.fixture(autouse=True)
async def clean_tables(client: httpx.AsyncClient) -> AsyncIterator[None]:
    """Every test starts with empty tables."""
    from sqlalchemy import text

    from core.database import get_database

    async with get_database().engine.begin() as conn:
        await conn.execute(text("TRUNCATE hero RESTART IDENTITY"))
    yield
