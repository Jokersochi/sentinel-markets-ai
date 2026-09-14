"""Privacy regression tests for exception telemetry."""

from fastapi import Request
from starlette.types import Scope

from app.core.errors import _request_route_template


class _RouteTemplate:
    path = "/subscription/{user_id}"


def test_request_route_template_redacts_concrete_path_parameters() -> None:
    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/subscription/123456",
        "headers": [],
        "route": _RouteTemplate(),
    }
    request = Request(scope)

    assert _request_route_template(request) == "/subscription/{user_id}"
    assert "123456" not in _request_route_template(request)


def test_request_route_template_fails_closed_when_route_is_unavailable() -> None:
    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/sensitive/concrete/path",
        "headers": [],
    }
    request = Request(scope)

    assert _request_route_template(request) == "unmatched"
