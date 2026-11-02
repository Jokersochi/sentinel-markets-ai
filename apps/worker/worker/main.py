"""Entrypoint for the standalone paper-pilot worker."""

from __future__ import annotations

import argparse
import asyncio

from worker.config import get_worker_settings
from worker.coordination import RedisWorkerCoordinator
from worker.logging import setup_logging
from worker.runtime import PilotWorker
from worker.schedule import PilotSchedule
from worker.service import HttpPilotApplicationService


def build_worker() -> PilotWorker:
    """Build the production worker from validated environment settings."""

    settings = get_worker_settings()
    service = HttpPilotApplicationService(
        api_base_url=settings.api_base_url,
        internal_token=settings.require_internal_token(),
        timeout_seconds=settings.request_timeout_seconds,
    )
    return PilotWorker(
        schedule=PilotSchedule(
            timezone_name=settings.timezone_name,
            window_start=settings.window_start,
            target_time=settings.target_time,
            window_end=settings.window_end,
        ),
        coordinator=RedisWorkerCoordinator(settings.redis_url),
        service=service,
        poll_interval_seconds=settings.poll_interval_seconds,
        lock_ttl_seconds=settings.lock_ttl_seconds,
        heartbeat_ttl_seconds=settings.heartbeat_ttl_seconds,
    )


async def run(*, manual: bool) -> int:
    """Run forever or execute one explicitly non-counting manual test."""

    settings = get_worker_settings()
    setup_logging(debug=settings.debug)
    worker = build_worker()
    try:
        if manual:
            result = await worker.run_manual()
            return 0 if result.run_id else 1
        await worker.run_forever()
        return 0
    finally:
        await worker.close()


def main() -> None:
    """CLI wrapper."""

    parser = argparse.ArgumentParser(description="Run the paper-only Sentinel pilot worker.")
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Execute one MANUAL_TEST session that never advances validation progress.",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(manual=args.manual)))


if __name__ == "__main__":
    main()
