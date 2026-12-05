"""Validación de punta a punta contra un servidor JWKS real (uvicorn + FastAPI, puerto libre)."""

import socket
import threading
import time
from collections.abc import Iterator

import pytest
import uvicorn
from fastapi import FastAPI

from ticketera_auth import JwksKeyProvider, Principal, TokenValidator
from ticketera_auth.testing import TestKeypair, issue_token

pytestmark = pytest.mark.integration


class JwksServer:
    def __init__(self, keypair: TestKeypair) -> None:
        self.calls = 0
        app = FastAPI()

        @app.get("/api/v1/auth/jwks")
        async def jwks():
            self.calls += 1
            return keypair.jwks

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_config=None, access_log=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def jwks_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/v1/auth/jwks"

    def start(self) -> None:
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("el servidor JWKS no arrancó")
            time.sleep(0.02)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


@pytest.fixture
def jwks_server(keypair) -> Iterator[JwksServer]:
    server = JwksServer(keypair)
    server.start()
    yield server
    server.stop()


async def test_valida_un_token_contra_el_jwks_real(jwks_server, keypair):
    validator = TokenValidator(JwksKeyProvider(jwks_server.jwks_url), issuer="identity")

    first = await validator.validate(issue_token(keypair, sub="u-1", roles=["admin"]))
    second = await validator.validate(issue_token(keypair, sub="u-2"))

    assert isinstance(first, Principal) and first.user_id == "u-1" and first.roles == {"admin"}
    assert isinstance(second, Principal) and second.user_id == "u-2"
    assert jwks_server.calls == 1


async def test_servidor_detenido_despues_de_la_primera_consulta(jwks_server, keypair):
    provider = JwksKeyProvider(
        jwks_server.jwks_url,
        ttl_seconds=0.1,
        min_interval_seconds=0.1,
        timeout_seconds=0.5,
        retry_backoff_seconds=(0.01,),
    )
    validator = TokenValidator(provider, issuer="identity")
    assert isinstance(await validator.validate(issue_token(keypair)), Principal)

    jwks_server.stop()
    time.sleep(0.2)  # venció el TTL y el intervalo mínimo: la próxima validación consulta y falla

    result = await validator.validate(issue_token(keypair, sub="u-stale"))

    assert isinstance(result, Principal) and result.user_id == "u-stale"
    assert jwks_server.calls == 1
    assert provider._last_ok is False  # sí intentó consultar, falló y usó las claves vencidas
