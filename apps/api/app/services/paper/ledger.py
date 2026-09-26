"""Hash-chained double-entry ledger helpers."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256

from app.models.paper import LedgerEntry
from app.services.paper.money import ZERO, money
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class LedgerLine:
    account_code: str
    debit_usd: Decimal = ZERO
    credit_usd: Decimal = ZERO


def entry_digest(
    *,
    previous_hash: str,
    transaction_id: str,
    sequence: int,
    account_code: str,
    debit_usd: Decimal,
    credit_usd: Decimal,
    created_at: datetime,
) -> str:
    """Build the deterministic ledger chain hash."""

    canonical = "|".join(
        (
            previous_hash,
            transaction_id,
            str(sequence),
            account_code,
            f"{money(debit_usd):.6f}",
            f"{money(credit_usd):.6f}",
            created_at.isoformat(),
        )
    )
    return sha256(canonical.encode()).hexdigest()


async def append_transaction(
    session: AsyncSession,
    *,
    account_id: int,
    transaction_id: str,
    lines: list[LedgerLine],
    description: str,
    created_at: datetime,
) -> list[LedgerEntry]:
    """Append a balanced transaction to one account's hash chain."""

    debits = money(sum((line.debit_usd for line in lines), ZERO))
    credits = money(sum((line.credit_usd for line in lines), ZERO))
    if debits != credits or debits <= ZERO:
        raise ValueError("Ledger transaction must contain equal positive debits and credits")

    tail = (
        await session.execute(
            select(LedgerEntry)
            .where(LedgerEntry.account_id == account_id)
            .order_by(LedgerEntry.sequence.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    sequence = tail.sequence + 1 if tail else 1
    previous_hash = tail.entry_hash if tail else GENESIS_HASH
    entries: list[LedgerEntry] = []
    for line in lines:
        debit = money(line.debit_usd)
        credit = money(line.credit_usd)
        digest = entry_digest(
            previous_hash=previous_hash,
            transaction_id=transaction_id,
            sequence=sequence,
            account_code=line.account_code,
            debit_usd=debit,
            credit_usd=credit,
            created_at=created_at,
        )
        entry = LedgerEntry(
            account_id=account_id,
            transaction_id=transaction_id,
            sequence=sequence,
            account_code=line.account_code,
            debit_usd=debit,
            credit_usd=credit,
            previous_hash=previous_hash,
            entry_hash=digest,
            description=description,
            created_at=created_at,
        )
        session.add(entry)
        entries.append(entry)
        previous_hash = digest
        sequence += 1
    await session.flush()
    return entries


async def next_transaction_number(session: AsyncSession, account_id: int) -> int:
    """Return a stable monotonic number useful in transaction identifiers."""

    count = await session.scalar(
        select(func.count(func.distinct(LedgerEntry.transaction_id))).where(
            LedgerEntry.account_id == account_id
        )
    )
    return int(count or 0) + 1
