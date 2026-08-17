"""Read-only access to canonical append-only paper-ledger evidence."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.paper_ledger import PaperLedgerEvent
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
        statement = select(PaperLedgerEvent)
        if before_sequence is not None:
            statement = statement.where(PaperLedgerEvent.sequence < before_sequence)
        statement = statement.order_by(PaperLedgerEvent.sequence.desc()).limit(limit + 1)

        rows = list((await session.scalars(statement)).all())
        has_more = len(rows) > limit
        visible = rows[:limit]
        events = [
            PaperLedgerEventResponse(
                sequence=row.sequence,
                timestamp=row.timestamp,
                version=row.version,
                event_type=row.event_type,
                payload_json=row.payload_json,
                previous_hash=row.previous_hash,
                record_hash=row.record_hash,
            )
            for row in visible
        ]
        next_before_sequence = events[-1].sequence if has_more and events else None
        return PaperLedgerResponse(
            events=events,
            has_more=has_more,
            next_before_sequence=next_before_sequence,
        )
