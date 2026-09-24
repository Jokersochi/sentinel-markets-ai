"""Synchronous demo handler that executes and persists an AnalysisJob."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import cast
from uuid import uuid4

from app.models import AnalysisJob, Asset
from app.models.analysis import Report
from app.services.analysis_persistence import AnalysisPersistenceService
from app.services.market_analysis import MarketAnalysisService
from sentinel_agents.pipeline import DeterministicMockPipeline
from sentinel_agents.schemas import AssetType, ReportOutput
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

ASSET_DISPLAY_NAMES: dict[str, str] = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "SPY": "SPDR S&P 500 ETF",
    "QQQ": "Invesco Nasdaq 100 ETF",
    "NVDA": "NVIDIA",
    "AAPL": "Apple",
    "XAU/USD": "Gold",
    "WTI": "WTI crude oil",
    "EUR/USD": "Euro / US dollar",
}


class AnalysisJobConflict(ValueError):
    """Raised when an idempotency key is reused for incompatible job state."""


class UnsupportedAnalysisAsset(ValueError):
    """Raised when the symbol is outside the configured demo fixture universe."""


class UnsupportedAnalysisTimeframe(ValueError):
    """Raised when a fixture timeframe has no matching source data."""


@dataclass(frozen=True)
class AnalysisJobExecution:
    """Persisted terminal state returned by the synchronous handler."""

    job: AnalysisJob
    report: ReportOutput | None


class AnalysisJobHandler:
    """Run the deterministic mock pipeline for a persisted job.

    The handler intentionally makes no network calls and never commits. The request's
    database dependency owns the outer transaction, so job creation, agent outputs, report,
    terminal status, and pipeline audit events either commit together or roll back together.
    """

    def __init__(
        self,
        *,
        pipeline: DeterministicMockPipeline | None = None,
        market_analysis: MarketAnalysisService | None = None,
    ) -> None:
        self._pipeline = pipeline or DeterministicMockPipeline()
        self._market_analysis = market_analysis or MarketAnalysisService()

    async def submit(
        self,
        session: AsyncSession,
        *,
        owner_subject: str,
        correlation_id: str,
        symbol: str,
        timeframe: str,
        idempotency_key: str,
    ) -> AnalysisJobExecution:
        """Create or replay a demo job, then persist the complete pipeline result."""
        normalized_symbol = symbol.strip().upper()
        if timeframe != "1d":
            raise UnsupportedAnalysisTimeframe(timeframe)
        try:
            request = self._market_analysis.build_fixture_input(
                normalized_symbol,
                timeframe=timeframe,
            )
            asset_type: AssetType = request.asset_type
            display_name = ASSET_DISPLAY_NAMES[normalized_symbol]
        except (KeyError, ValueError) as exc:
            raise UnsupportedAnalysisAsset(normalized_symbol) from exc

        scoped_key = hashlib.sha256(
            f"{owner_subject}\0{idempotency_key.strip()}".encode()
        ).hexdigest()
        existing = await session.scalar(
            select(AnalysisJob).where(AnalysisJob.idempotency_key == scoped_key)
        )
        if existing is not None:
            return await self._resume_or_replay(
                session,
                job=existing,
                symbol=normalized_symbol,
                asset_type=asset_type,
                timeframe=timeframe,
            )

        asset = await self._get_or_create_asset(
            session,
            symbol=normalized_symbol,
            asset_type=asset_type,
            display_name=display_name,
        )
        job = AnalysisJob(
            request_id=str(uuid4()),
            correlation_id=correlation_id,
            idempotency_key=scoped_key,
            owner_subject=owner_subject,
            asset_id=asset.id,
            symbol=normalized_symbol,
            asset_type=asset_type,
            timeframe=timeframe,
            mode="demo",
        )
        try:
            async with session.begin_nested():
                session.add(job)
                await session.flush()
        except IntegrityError as exc:
            # A concurrent request may have won the unique idempotency-key insert.
            # The savepoint keeps the caller's transaction usable for the lookup below.
            existing = await session.scalar(
                select(AnalysisJob).where(AnalysisJob.idempotency_key == scoped_key)
            )
            if existing is None:
                raise AnalysisJobConflict("analysis job could not be created") from exc
            return await self._resume_or_replay(
                session,
                job=existing,
                symbol=normalized_symbol,
                asset_type=asset_type,
                timeframe=timeframe,
            )

        result = self._pipeline.run(request)
        report_record = await AnalysisPersistenceService.persist_pipeline_result(
            session,
            job_id=job.id,
            result=result,
        )
        return AnalysisJobExecution(
            job=job,
            report=self._report_output(report_record) if report_record is not None else None,
        )

    @staticmethod
    async def _get_or_create_asset(
        session: AsyncSession,
        *,
        symbol: str,
        asset_type: str,
        display_name: str,
    ) -> Asset:
        asset = await session.scalar(
            select(Asset).where(Asset.symbol == symbol, Asset.asset_type == asset_type)
        )
        if asset is not None:
            if not asset.is_enabled:
                raise UnsupportedAnalysisAsset(symbol)
            return asset

        candidate = Asset(symbol=symbol, asset_type=asset_type, display_name=display_name)
        try:
            async with session.begin_nested():
                session.add(candidate)
                await session.flush()
        except IntegrityError as exc:
            # Handle concurrent first use of a canonical asset without poisoning the
            # outer AnalysisJob transaction.
            asset = await session.scalar(
                select(Asset).where(Asset.symbol == symbol, Asset.asset_type == asset_type)
            )
            if asset is None:
                raise AnalysisJobConflict("canonical asset could not be created") from exc
            if not asset.is_enabled:
                raise UnsupportedAnalysisAsset(symbol) from exc
            return cast(Asset, asset)
        return candidate

    async def _resume_or_replay(
        self,
        session: AsyncSession,
        *,
        job: AnalysisJob,
        symbol: str,
        asset_type: AssetType,
        timeframe: str,
    ) -> AnalysisJobExecution:
        if (job.symbol, job.asset_type, job.timeframe) != (symbol, asset_type, timeframe):
            raise AnalysisJobConflict("Idempotency-Key was already used for a different analysis")
        if job.mode != "demo":
            raise AnalysisJobConflict("Idempotency-Key belongs to a non-demo analysis job")

        if job.status == "completed":
            record = await session.scalar(select(Report).where(Report.job_id == job.id))
            if record is None:
                raise AnalysisJobConflict("completed analysis job is missing its report")
            return AnalysisJobExecution(job=job, report=self._report_output(record))
        if job.status == "blocked":
            if job.error_code != "compliance_blocked":
                raise AnalysisJobConflict("blocked analysis job has an unexpected error state")
            return AnalysisJobExecution(job=job, report=None)
        if job.status not in {"queued", "running"}:
            raise AnalysisJobConflict("analysis job is not in a resumable state")

        try:
            request = self._market_analysis.build_fixture_input(symbol, timeframe=timeframe)
        except ValueError as exc:
            raise UnsupportedAnalysisAsset(symbol) from exc
        result = self._pipeline.run(request)
        record = await AnalysisPersistenceService.persist_pipeline_result(
            session,
            job_id=job.id,
            result=result,
        )
        return AnalysisJobExecution(
            job=job,
            report=self._report_output(record) if record is not None else None,
        )

    @staticmethod
    def _report_output(record: Report) -> ReportOutput:
        return ReportOutput.model_validate(record.output_json)
