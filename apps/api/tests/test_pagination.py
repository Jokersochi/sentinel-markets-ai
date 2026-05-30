from app.schemas.pagination import pagination_params
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


def _make_app() -> FastAPI:
    app = FastAPI()

    @app.get("/test")
    def _endpoint(params: dict[str, int] = Depends(pagination_params)) -> dict[str, int]:  # noqa: B008
        return params

    return app


def test_pagination_params_defaults() -> None:
    client = TestClient(_make_app())
    response = client.get("/test")
    assert response.json() == {"page": 1, "per_page": 20}


def test_pagination_params_custom() -> None:
    client = TestClient(_make_app())
    response = client.get("/test?page=3&per_page=50")
    assert response.json() == {"page": 3, "per_page": 50}


def test_pagination_params_edge_values() -> None:
    client = TestClient(_make_app())
    response = client.get("/test?page=1&per_page=100")
    assert response.json() == {"page": 1, "per_page": 100}
