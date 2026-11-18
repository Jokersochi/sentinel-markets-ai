"""PostgreSQL coverage for concurrent first-use paper accounts."""

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
import pytest_asyncio
from app.core.config import Settings
from app.db.base import Base
from app.models.paper import EquitySnapshot, LedgerEntry, PaperAccount, RiskProfile
from app.services.paper.execution import PaperTradingService
from app.services.paper.quotes import ConfiguredPaperQuoteProvider
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest_asyncio.fixture
async def postgres_sessions() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    url = os.environ.get("PAPER_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("PAPER_TEST_POSTGRES_URL is required for PostgreSQL concurrency coverage")
    schema = f"paper_test_{uuid4().hex}"
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Give competing requests time to observe the same missing row.
            await conn.execute(
                text(
                    "CREATE FUNCTION slow_insert() RETURNS trigger LANGUAGE plpgsql AS $$ "
                    "BEGIN PERFORM pg_sleep(0.1); RETURN NEW; END $$"
                )
            )
            for table in ("paper_risk_profiles", "paper_accounts"):
                await conn.execute(
                    text(
                        f"CREATE TRIGGER slow_insert BEFORE INSERT ON {table} "
                        "FOR EACH ROW EXECUTE FUNCTION slow_insert()"
                    )
                )
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


def service(session: AsyncSession) -> PaperTradingService:
    return PaperTradingService(
        session, Settings(environment="test"), ConfiguredPaperQuoteProvider()
    )


@pytest.mark.parametrize(
    ("owners", "profile_seeded"),
    [(["same"] * 8, False), ([f"owner-{n}" for n in range(8)], False), (["same"] * 8, True)],
)
async def test_concurrent_initialization_is_atomic(
    postgres_sessions: async_sessionmaker[AsyncSession], owners: list[str], profile_seeded: bool
) -> None:
    if profile_seeded:
        async with postgres_sessions() as session, session.begin():
            await service(session).ensure_account("profile-seed")
    barrier = asyncio.Barrier(len(owners))
    read_barrier = asyncio.Barrier(len(owners))

    async def create(owner: str) -> int:
        async with postgres_sessions() as session, session.begin():
            original_scalar = session.scalar
            first_account_read = True

            async def synchronize_first_read(*args: Any, **kwargs: Any) -> Any:
                nonlocal first_account_read
                result = await original_scalar(*args, **kwargs)
                if first_account_read and "FROM paper_accounts" in str(args[0]):
                    first_account_read = False
                    await read_barrier.wait()
                return result

            await barrier.wait()
            with patch.object(session, "scalar", side_effect=synchronize_first_read):
                account, _ = await service(session).ensure_account(owner)
            return account.id

    results = await asyncio.gather(*(create(owner) for owner in owners), return_exceptions=True)
    assert all(isinstance(result, int) for result in results), results
    ids = [result for result in results if isinstance(result, int)]
    assert len(set(ids)) == len(set(owners))
    account_count = len(set(owners)) + int(profile_seeded)
    async with postgres_sessions() as session:
        assert await session.scalar(select(func.count(RiskProfile.id))) == 1
        assert await session.scalar(select(func.count(PaperAccount.id))) == account_count
        assert await session.scalar(select(func.count(EquitySnapshot.id))) == account_count
        assert await session.scalar(select(func.count(LedgerEntry.id))) == 2 * account_count
        for account_id in set(ids):
            lines = list(
                await session.scalars(
                    select(LedgerEntry)
                    .where(LedgerEntry.account_id == account_id)
                    .order_by(LedgerEntry.sequence)
                )
            )
            assert [line.account_code for line in lines] == ["PAPER_CASH", "PAPER_CAPITAL"]
            assert sum(line.debit_usd for line in lines) == sum(line.credit_usd for line in lines)


async def test_initialization_rolls_back_with_caller(
    postgres_sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with postgres_sessions() as session:
        await service(session).ensure_account("rollback-owner")
        await session.rollback()
    async with postgres_sessions() as session:
        for model in (RiskProfile, PaperAccount, EquitySnapshot, LedgerEntry):
            assert await session.scalar(select(func.count()).select_from(model)) == 0
