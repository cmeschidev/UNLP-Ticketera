import httpx
import pytest
from fastapi import FastAPI

from ticketera_logging import RequestLogMiddleware, shutdown_logging

pytestmark = pytest.mark.integration


def make_app() -> FastAPI:
    app = FastAPI()

    @app.get("/api/v1/ping")
    async def ping():
        return {"ok": True}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    app.add_middleware(RequestLogMiddleware)
    return app


async def test_bitacora_consultable_en_log_entry(log_to_db, fetch_entries):
    service = log_to_db()
    transport = httpx.ASGITransport(app=make_app())

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        responses = [
            await client.get("/api/v1/ping"),
            await client.get("/api/v1/ping?page=2"),
            await client.get("/no/existe"),
            await client.get("/health"),
        ]
    shutdown_logging()

    rows = fetch_entries(service, "event = 'http_request'")
    assert len(rows) == 3
    assert [r["request_id"] for r in rows] == [r.headers["X-Request-ID"] for r in responses[:3]]
    assert [r["payload"]["status_code"] for r in rows] == [200, 200, 404]
    assert [r["level"] for r in rows] == ["info", "info", "warning"]
    for row in rows:
        assert row["payload"]["request_id"] == row["request_id"]
        assert row["payload"]["duration_ms"] > 0
