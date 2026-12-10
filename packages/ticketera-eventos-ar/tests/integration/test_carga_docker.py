"""Carga real contra identity y catalog levantados con Docker (marker `integration`).

Por defecto levanta `db`, `redis`, `db-init`, `identity` y `catalog` del compose raíz en un proyecto
aparte (`ticketera-semilla-test`), con puertos propios, y lo baja con `down -v` al terminar. Si ya hay un
entorno, se usa definiendo `TICKETERA_IDENTITY_URL` y `TICKETERA_CATALOG_URL`.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import httpx
import pytest

from ticketera_eventos_ar.carga import cli
from ticketera_eventos_ar.carga.orquestador import email_owner

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[4]
PROYECTO = "ticketera-semilla-test"
PUERTOS = {
    "IDENTITY_API_PORT": "18001",
    "CATALOG_API_PORT": "18002",
    "IDENTITY_UI_PORT": "13001",
    "CATALOG_UI_PORT": "13002",
    "POSTGRES_PORT": "15432",
    "REDIS_PORT": "16379",
}
ADMIN = ("admin@ticketera.local", "admin1234")


@pytest.fixture(scope="module")
def entorno():
    if os.environ.get("TICKETERA_IDENTITY_URL") and os.environ.get("TICKETERA_CATALOG_URL"):
        yield os.environ["TICKETERA_IDENTITY_URL"], os.environ["TICKETERA_CATALOG_URL"]
        return
    env = {**os.environ, **PUERTOS, "SERVICES": "identity,catalog"}
    compose = ["docker", "compose", "-p", PROYECTO, "-f", str(RAIZ / "docker-compose.yml")]
    subprocess.run(
        [*compose, "up", "--build", "--wait", "db", "redis", "db-init", "identity", "catalog"],
        cwd=RAIZ,
        env=env,
        check=True,
        timeout=1800,
    )
    try:
        yield f"http://localhost:{PUERTOS['IDENTITY_API_PORT']}", f"http://localhost:{PUERTOS['CATALOG_API_PORT']}"
    finally:
        subprocess.run([*compose, "down", "-v"], cwd=RAIZ, env=env, check=False, timeout=600)


def _publicados(catalog: str) -> list[dict]:
    items, page = [], 1
    while True:
        r = httpx.get(f"{catalog}/api/v1/events", params={"page": page, "size": 100}, timeout=10)
        r.raise_for_status()
        datos = r.json()
        items += datos["items"]
        if page * datos["size"] >= datos["total"]:
            return items
        page += 1


def _productoras(estado: Path, corrida: str) -> set[str]:
    registro = json.loads((estado / "corridas" / f"{corrida}.json").read_text(encoding="utf-8"))
    return set(registro["owners"])


def test_carga_reanudacion_y_owners(entorno, tmp_path, capsys):
    identity, catalog = entorno
    corrida = f"it{os.getpid()}"
    args = [
        "--eventos", "10", "--borradores", "20", "--corrida", corrida, "--estado", str(tmp_path),
        "--identity-url", identity, "--catalog-url", catalog,
        "--admin-email", ADMIN[0], "--admin-password", ADMIN[1],
    ]  # fmt: skip
    antes = {e["id"] for e in _publicados(catalog)}

    assert cli.main(args) == cli.OK, capsys.readouterr()
    salida = capsys.readouterr().out
    assert "publicados: 8" in salida and "borradores: 2" in salida

    nuevos = [e for e in _publicados(catalog) if e["id"] not in antes]
    assert len(nuevos) == 8
    for e in nuevos:
        assert e["tipo"] in {"concierto", "jazz", "teatro", "electronica", "folk", "danza"}
        assert e["lugar"] and e["direccion"] and e["sectores"]

    admin = httpx.post(f"{identity}/api/v1/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, timeout=10)
    token = admin.json()["access_token"]
    owners = httpx.get(
        f"{identity}/api/v1/users",
        params={"email": f"+{corrida}@", "size": 100},
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    ).json()["items"]
    assert owners
    assert {u["email"] for u in owners} == {email_owner(slug, corrida) for slug in _productoras(tmp_path, corrida)}
    assert all("event_owner" in u["roles"] and "customer" not in u["roles"] for u in owners)
    assert {e["owner_id"] for e in nuevos} <= {u["id"] for u in owners}

    # reanudar la misma corrida no crea nada
    assert cli.main(args) == cli.OK
    salida = capsys.readouterr().out
    assert "salteados: 10" in salida and "owners creados: 0" in salida
    assert len([e for e in _publicados(catalog) if e["id"] not in antes]) == 8
