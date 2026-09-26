"""HTTP client for the market API used by the Telegram bot."""

from http import HTTPStatus
from types import TracebackType
from typing import Any, Self, TypeVar
from urllib.parse import quote

import httpx
from pydantic import AliasChoices, BaseModel, Field, ValidationError

from bot.config import BotSettings


class QuotePayload(BaseModel):
    """Market quote payload returned by the API."""

    symbol: str
    price: float
    source: str
    change_percent_24h: float


class NewsItemPayload(BaseModel):
    """Market news item payload returned by the API."""

    title: str
    source: str
    url: str | None = None


class MacroSnapshotPayload(BaseModel):
    """Macro snapshot payload returned by the API."""

    dxy: float
    us10y: float
    vix: float
    source: str


class BriefPayload(BaseModel):
    """Daily market brief payload returned by the API."""

    mode: str
    summary: str
    macro: MacroSnapshotPayload
    headlines: list[NewsItemPayload]
    watchlist: list[QuotePayload]
    disclaimer: str


class AnalyzePayload(BaseModel):
    """Single-symbol analysis payload returned by the API."""

    mode: str
    symbol: str
    quote: QuotePayload
    stance: str
    risk_score: int
    confidence: float
    factors: list[str]
    disclaimer: str


class PaperAccountPayload(BaseModel):
    """Owner paper-account summary."""

    profile: str = Field(
        default="PAPER_AGGRESSIVE_1000",
        validation_alias=AliasChoices("profile", "profile_name"),
    )
    initial_capital_usd: float = Field(
        default=1000.0,
        validation_alias=AliasChoices("initial_capital_usd", "initial_capital"),
    )
    cash_balance_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("cash_balance_usd", "cash_usd", "cash_balance", "cash"),
    )
    equity_usd: float = Field(default=0.0, validation_alias=AliasChoices("equity_usd", "equity"))
    market_value_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("market_value_usd", "market_value"),
    )


class PaperPositionPayload(BaseModel):
    """Open paper position returned by the API."""

    symbol: str
    quantity: float = Field(default=0.0, validation_alias=AliasChoices("quantity", "open_quantity"))
    market_value_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("market_value_usd", "market_value"),
    )
    unrealized_pnl_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("unrealized_pnl_usd", "unrealized_pnl"),
    )


class PaperRiskPayload(BaseModel):
    """Server-side paper risk state."""

    profile: str = "PAPER_AGGRESSIVE_1000"
    initial_capital_usd: float = 1000.0
    daily_stop_usd: float = Field(
        default=100.0,
        validation_alias=AliasChoices("daily_stop_usd", "daily_stop"),
    )
    max_drawdown_usd: float = Field(
        default=150.0,
        validation_alias=AliasChoices("max_drawdown_usd", "max_drawdown"),
    )
    max_position_usd: float = Field(
        default=200.0,
        validation_alias=AliasChoices("max_position_usd", "max_position"),
    )
    max_open_positions: int = 3
    daily_loss_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("daily_loss_usd", "daily_loss"),
    )
    drawdown_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("drawdown_usd", "drawdown"),
    )
    daily_stop_active: bool = False
    drawdown_kill_switch: bool = Field(
        default=False,
        validation_alias=AliasChoices("drawdown_kill_switch", "kill_switch_active"),
    )
    real_trading_allowed: bool = False


class PaperStatisticsPayload(BaseModel):
    """Verified statistics derived from fills."""

    net_pnl_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("net_pnl_usd", "net_pnl", "total_pnl_usd"),
    )
    realized_pnl_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("realized_pnl_usd", "realized_pnl"),
    )
    unrealized_pnl_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("unrealized_pnl_usd", "unrealized_pnl"),
    )
    commissions_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("commissions_usd", "commissions"),
    )
    slippage_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("slippage_usd", "slippage"),
    )
    win_rate: float | None = Field(
        default=None,
        validation_alias=AliasChoices("win_rate_percent", "win_rate"),
    )
    profit_factor: float | None = None
    expectancy_usd: float | None = Field(
        default=None,
        validation_alias=AliasChoices("expectancy_usd", "expectancy"),
    )
    closed_trades: int = Field(
        default=0,
        validation_alias=AliasChoices("closed_trades", "closed_trade_count"),
    )


class ReconciliationPayload(BaseModel):
    """Latest ledger reconciliation status."""

    status: str = "UNKNOWN"
    ok: bool | None = None
    expected_cash_usd: float = 0.0
    actual_cash_usd: float = 0.0
    discrepancy_usd: float = Field(
        default=0.0,
        validation_alias=AliasChoices("discrepancy_usd", "cash_discrepancy_usd", "difference_usd"),
    )
    checked_at: str | None = None
    message: str | None = Field(
        default=None,
        validation_alias=AliasChoices("details", "message", "reason"),
    )


class PilotRunPayload(BaseModel):
    """One audited paper-pilot attempt."""

    kind: str
    status: str
    counts_toward_validation: bool = False


class PilotPayload(BaseModel):
    """Read-only daily pilot progress."""

    status: str = "NOT_STARTED"
    total_attempts: int = 0
    runs: list[PilotRunPayload] = Field(default_factory=list)
    valid_sessions: int = Field(
        default=0,
        validation_alias=AliasChoices("valid_sessions", "completed_sessions", "sessions"),
    )
    required_sessions: int = Field(
        default=5,
        validation_alias=AliasChoices("required_sessions", "target_sessions"),
    )
    observation_sessions: int = Field(
        default=0,
        validation_alias=AliasChoices("observation_sessions", "observations"),
    )
    next_run_at: str | None = Field(
        default=None,
        validation_alias=AliasChoices("next_run_at", "next_scheduled_at"),
    )
    last_decision: str | None = Field(
        default=None,
        validation_alias=AliasChoices("last_decision", "decision"),
    )


class MarketApiError(RuntimeError):
    """Base exception for bot-facing market API failures."""


class MarketApiUnavailableError(MarketApiError):
    """Raised when the market API cannot be reached or returns an unexpected failure."""


class MarketApiUnauthorizedError(MarketApiError):
    """Raised when the configured owner token is missing or rejected."""


class SymbolNotFoundError(MarketApiError):
    """Raised when the market API does not know a requested symbol."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"Unknown symbol: {symbol}")


PayloadT = TypeVar("PayloadT", bound=BaseModel)


class MarketApiClient:
    """Small async client for the FastAPI market endpoints."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 10.0,
        access_token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._access_token = access_token.strip() if access_token else None
        self._client = client
        self._owns_client = client is None

    @classmethod
    def from_settings(cls, settings: BotSettings) -> Self:
        """Build a market API client from bot settings."""

        return cls(
            settings.api_base_url,
            timeout_seconds=settings.request_timeout_seconds,
            access_token=settings.owner_api_token,
        )

    async def __aenter__(self) -> Self:
        self._ensure_client()
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def fetch_brief(self) -> BriefPayload:
        """Fetch the daily market brief."""

        response = await self._get("/api/v1/brief")
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for /brief."
            )
        return self._parse_payload(response, BriefPayload)

    async def analyze_symbol(self, symbol: str) -> AnalyzePayload:
        """Fetch analysis for one symbol."""

        normalized_symbol = symbol.strip().upper()
        response = await self._get(f"/api/v1/analyze/{quote(normalized_symbol, safe='')}")
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise SymbolNotFoundError(normalized_symbol)
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for {normalized_symbol}."
            )
        return self._parse_payload(response, AnalyzePayload)

    async def fetch_price(self, symbol: str) -> dict[str, Any]:
        """Fetch current price for a symbol."""
        normalized_symbol = symbol.strip().upper()
        response = await self._get(f"/api/v1/price/{quote(normalized_symbol, safe='')}")
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise SymbolNotFoundError(normalized_symbol)
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for {normalized_symbol}."
            )
        try:
            result: dict[str, Any] = response.json()
        except ValueError as exc:
            msg = "Market API returned invalid JSON for price."
            raise MarketApiUnavailableError(msg) from exc
        return result

    async def fetch_paper_account(self) -> PaperAccountPayload:
        """Fetch owner paper-account balances."""

        return await self._fetch_owner_payload(
            "/api/v1/paper/account", PaperAccountPayload, "account"
        )

    async def fetch_paper_positions(self) -> list[PaperPositionPayload]:
        """Fetch open paper positions."""

        response = await self._owner_get("/api/v1/paper/positions")
        data = self._response_json(response, "positions")
        candidate = data.get("positions", data) if isinstance(data, dict) else data
        if not isinstance(candidate, list):
            msg = "Market API returned an unexpected positions response shape."
            raise MarketApiUnavailableError(msg)
        try:
            return [PaperPositionPayload.model_validate(item) for item in candidate]
        except ValidationError as exc:
            msg = "Market API returned an unexpected positions response shape."
            raise MarketApiUnavailableError(msg) from exc

    async def fetch_paper_risk(self) -> PaperRiskPayload:
        """Fetch current server-side risk state."""

        return await self._fetch_owner_payload("/api/v1/paper/risk", PaperRiskPayload, "risk")

    async def fetch_paper_statistics(self) -> PaperStatisticsPayload:
        """Fetch verified paper statistics."""

        return await self._fetch_owner_payload(
            "/api/v1/paper/statistics", PaperStatisticsPayload, "statistics"
        )

    async def fetch_reconciliation(self) -> ReconciliationPayload:
        """Fetch the latest paper reconciliation result."""

        return await self._fetch_owner_payload(
            "/api/v1/paper/reconciliation", ReconciliationPayload, "reconciliation"
        )

    async def fetch_pilot(self) -> PilotPayload:
        """Fetch daily paper pilot progress."""

        response = await self._owner_get("/api/v1/pilot")
        data = self._response_json(response, "pilot")
        candidate = data.get("pilot", data) if isinstance(data, dict) else data
        if isinstance(candidate, dict) and isinstance(candidate.get("progress"), dict):
            candidate = {**candidate, **candidate["progress"]}
        try:
            return PilotPayload.model_validate(candidate)
        except ValidationError as exc:
            msg = "Market API returned an unexpected pilot response shape."
            raise MarketApiUnavailableError(msg) from exc

    async def _fetch_owner_payload[OwnerPayloadT: BaseModel](
        self,
        path: str,
        payload_type: type[OwnerPayloadT],
        envelope: str,
    ) -> OwnerPayloadT:
        response = await self._owner_get(path)
        data = self._response_json(response, path)
        candidate = data.get(envelope, data) if isinstance(data, dict) else data
        try:
            return payload_type.model_validate(candidate)
        except ValidationError as exc:
            msg = f"Market API returned an unexpected response shape for {path}."
            raise MarketApiUnavailableError(msg) from exc

    async def _owner_get(self, path: str) -> httpx.Response:
        if not self._access_token:
            msg = "OWNER_API_TOKEN is required for owner-only commands."
            raise MarketApiUnauthorizedError(msg)
        response = await self._get(path)
        if response.status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            raise MarketApiUnauthorizedError("Market API rejected the owner token.")
        if response.status_code != HTTPStatus.OK:
            raise MarketApiUnavailableError(
                f"Market API returned {response.status_code} for {path}."
            )
        return response

    @staticmethod
    def _response_json(response: httpx.Response, context: str) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            msg = f"Market API returned invalid JSON for {context}."
            raise MarketApiUnavailableError(msg) from exc

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout_seconds,
            )
        return self._client

    async def _get(self, path: str) -> httpx.Response:
        try:
            headers = (
                {"Authorization": f"Bearer {self._access_token}"} if self._access_token else None
            )
            return await self._ensure_client().get(path, headers=headers)
        except httpx.TimeoutException as exc:
            msg = "Market API request timed out."
            raise MarketApiUnavailableError(msg) from exc
        except httpx.HTTPError as exc:
            msg = "Market API is unavailable."
            raise MarketApiUnavailableError(msg) from exc

    @staticmethod
    def _parse_payload(response: httpx.Response, payload_type: type[PayloadT]) -> PayloadT:
        try:
            data: dict[str, Any] = response.json()
        except ValueError as exc:
            msg = "Market API returned invalid JSON."
            raise MarketApiUnavailableError(msg) from exc

        try:
            return payload_type.model_validate(data)
        except ValidationError as exc:
            msg = "Market API returned an unexpected response shape."
            raise MarketApiUnavailableError(msg) from exc
