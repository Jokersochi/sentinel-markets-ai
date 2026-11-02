"""Internal API boundary used by the paper-pilot worker."""

from __future__ import annotations

from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field

from worker.models import PilotRunRequest, PilotRunResult


class PilotApplicationService(Protocol):
    """Port implemented by an API client or an in-process test fake."""

    async def run(self, request: PilotRunRequest) -> PilotRunResult:
        """Execute one idempotent paper-only pilot application command."""


class _PilotRunResponse(BaseModel):
    """Strictly validate fields required from the internal API."""

    run_id: str = Field(min_length=1)
    status: Literal["COMPLETED"]

    model_config = ConfigDict(extra="allow")


class HttpPilotApplicationService:
    """Authenticated adapter for the API-owned pilot application service."""

    def __init__(
        self,
        *,
        api_base_url: str,
        internal_token: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._endpoint = f"{api_base_url}/api/v1/pilot/run"
        self._internal_token = internal_token
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    async def run(self, request: PilotRunRequest) -> PilotRunResult:
        """Request a paper session; never transmit a live execution mode."""

        payload = {
            "execution_mode": "PAPER",
            "session_kind": request.session_kind.value,
            "scheduled_for": request.scheduled_for.isoformat(),
            "counts_toward_validation": request.counts_toward_validation,
        }
        headers = {
            "Authorization": f"Bearer {self._internal_token}",
            "Idempotency-Key": request.idempotency_key,
            "X-Sentinel-Actor": "PILOT_WORKER",
        }
        async with httpx.AsyncClient(
            timeout=self._timeout_seconds, transport=self._transport
        ) as client:
            response = await client.post(self._endpoint, json=payload, headers=headers)
            response.raise_for_status()
        parsed = _PilotRunResponse.model_validate(response.json())
        return PilotRunResult(run_id=parsed.run_id, status=parsed.status)
