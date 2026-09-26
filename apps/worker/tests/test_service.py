"""Internal HTTP contract and paper-only safety tests."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import ValidationError
from worker.models import PilotRunRequest, SessionKind
from worker.service import HttpPilotApplicationService

MOSCOW = ZoneInfo("Europe/Moscow")


async def test_http_adapter_sends_only_paper_mode() -> None:
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["payload"] = json.loads(request.content)
        observed["authorization"] = request.headers["Authorization"]
        observed["idempotency_key"] = request.headers["Idempotency-Key"]
        observed["actor"] = request.headers["X-Sentinel-Actor"]
        return httpx.Response(200, json={"run_id": "run-1", "status": "COMPLETED"})

    service = HttpPilotApplicationService(
        api_base_url="http://api.internal",
        internal_token="worker-secret",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )
    request = PilotRunRequest(
        session_kind=SessionKind.OBSERVATION_ONLY,
        scheduled_for=datetime(2026, 8, 12, 19, 5, tzinfo=MOSCOW),
        idempotency_key="paper-pilot:2026-08-12",
    )

    result = await service.run(request)

    assert result.run_id == "run-1"
    assert observed["payload"] == {
        "execution_mode": "PAPER",
        "session_kind": "OBSERVATION_ONLY",
        "scheduled_for": "2026-08-12T19:05:00+03:00",
        "counts_toward_validation": False,
    }
    assert observed["authorization"] == "Bearer worker-secret"
    assert observed["idempotency_key"] == request.idempotency_key
    assert observed["actor"] == "PILOT_WORKER"


async def test_http_adapter_does_not_accept_failed_http_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(503, json={"error": {"code": "pilot_unavailable"}})

    service = HttpPilotApplicationService(
        api_base_url="http://api.internal",
        internal_token="worker-secret",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )
    request = PilotRunRequest(
        session_kind=SessionKind.MANUAL_TEST,
        scheduled_for=datetime(2026, 8, 12, 12, 0, tzinfo=MOSCOW),
        idempotency_key="paper-pilot:manual:test",
    )

    with pytest.raises(httpx.HTTPStatusError):
        await service.run(request)


@pytest.mark.parametrize("status", ["STARTED", "FAILED", "completed", "SUCCEEDED"])
async def test_http_adapter_accepts_only_exact_completed_status(status: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"run_id": "run-2", "status": status})

    service = HttpPilotApplicationService(
        api_base_url="http://api.internal",
        internal_token="worker-secret",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )
    request = PilotRunRequest(
        session_kind=SessionKind.VALID_SCHEDULED,
        scheduled_for=datetime(2026, 8, 12, 19, 5, tzinfo=MOSCOW),
        idempotency_key="paper-pilot:2026-08-12",
    )

    with pytest.raises(ValidationError, match="COMPLETED"):
        await service.run(request)
