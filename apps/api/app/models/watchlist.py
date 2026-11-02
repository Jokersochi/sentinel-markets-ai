"""Server-authoritative user watchlist model."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WatchlistItem(Base):
    """A normalized asset saved for one authenticated JWT subject."""

    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint("owner_subject", "symbol", name="uq_watchlist_owner_symbol"),
    )

    owner_subject: Mapped[str] = mapped_column(String(255), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    asset_type: Mapped[str] = mapped_column(String(32))
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
