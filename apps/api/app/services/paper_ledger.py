"""Read-only access to canonical append-only paper-ledger evidence."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.paper_ledger import paper_ledger_events
from app.schemas.paper import PaperLedgerEventResponse, PaperLedgerResponse


class PaperLedgerService:
    """Read canonical ledger rows without reconstructing or fabricating trades."""

    async def list_events(
        self,
        session: AsyncSession,
        *,
        limit: int,
        before_sequence: int | None,
    ) -> PaperLedgerResponse:
        statement = select(paper_ledger_events)
        if before_sequence is not None:
            statement = statement.where(paper_ledger_events.c.sequence < before_sequence)
        statement = statement.order_by(paper_ledger_events.c.sequence.desc()).limit(limit + 1)

        rows = list((await session.execute(statement)).mappings().all())
        has_more = len(rows) > limit
        visible = rows[:limit]
        events = [
            PaperLedgerEventResponse(
                sequence=int(row["sequence"]),
                timestamp=str(row["timestamp"]),
                version=str(row["version"]),
                event_type=str(row["event_type"]),
                payload_json=str(row["payload_json"]),
                previous_hash=str(row["previous_hash"]),
                record_hash=str(row["record_hash"]),
            )
            for row in visible
        ]
        next_before_sequence = events[-1].sequence if has_more and events else None
        return PaperLedgerResponse(
            events=events,
            has_more=has_more,
            next_before_sequence=next_before_sequence,
        )
