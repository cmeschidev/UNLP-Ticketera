"""API contra PostgreSQL real: preferencias y vistas, con aislamiento entre usuarios."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import KEYPAIR
from sqlalchemy import inspect, select, text
from sqlmodel import Session

from recommendations.infrastructure.models import VistaRow
from recommendations.infrastructure.sql import SqlVistas
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"
AHORA = datetime(2026, 12, 13, 15, 30, 20, tzinfo=UTC)


@pytest.fixture
def reloj_fijo(container, monkeypatch):
    import recommendations.container as cont

    class Reloj:
        instante = AHORA

        def ahora(self):
            return self.instante

    reloj = Reloj()
    monkeypatch.setattr(cont, "RelojDelSistema", lambda: reloj)
    container.__dict__.pop("reloj", None)
    container.__dict__.pop("deps", None)
    container._reloj = reloj
    # deps ya cacheado usaría otro reloj: se reconstruye sin caché
    container.__dict__.pop("deps", None)
    return reloj


def token(u=U1):
    return issue_token(KEYPAIR, sub=u, roles=["customer"])


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


async def test_preferencias_roundtrip_y_aislamiento(client, db):
    r = await client.put(
        "/api/v1/preferencias",
        json={"provincia": "Santa Fe", "ciudad": "Rosario", "tipos": ["folk", "jazz"]},
        headers=bearer(token()),
    )
    assert r.status_code == 200
    assert r.json() == {"usuario_id": U1, "provincia": "Santa Fe", "ciudad": "Rosario", "tipos": ["folk", "jazz"]}

    propio = await client.get("/api/v1/preferencias", headers=bearer(token()))
    ajeno = await client.get("/api/v1/preferencias", headers=bearer(token(U2)))
    servicio = await client.get(
        "/api/v1/preferencias",
        headers=bearer(issue_service_token(KEYPAIR, "otro", roles=["catalog:reader"])),
    )
    assert propio.json()["tipos"] == ["folk", "jazz"]
    assert ajeno.json() == {"usuario_id": U2, "provincia": None, "ciudad": None, "tipos": []}
    assert servicio.status_code == 403


async def test_preferencias_persisten_tras_relogin_y_limpiar_no_borra_vistas(client, db):
    """Guardar -> releer (sesión nueva) -> limpiar: las vistas quedan intactas."""
    from sqlalchemy import select as _select
    from sqlmodel import Session as _Session

    guardado = await client.put(
        "/api/v1/preferencias",
        json={"provincia": "Tierra del Fuego", "ciudad": "Ushuaia", "tipos": ["folk"]},
        headers=bearer(token()),
    )
    assert guardado.status_code == 200
    vista = await client.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
    assert vista.status_code == 200

    releido = await client.get("/api/v1/preferencias", headers=bearer(token(U1)))
    assert releido.json() == {
        "usuario_id": U1,
        "provincia": "Tierra del Fuego",
        "ciudad": "Ushuaia",
        "tipos": ["folk"],
    }

    limpio = await client.put(
        "/api/v1/preferencias",
        json={"provincia": None, "ciudad": None, "tipos": []},
        headers=bearer(token()),
    )
    assert limpio.json()["tipos"] == []
    releido2 = await client.get("/api/v1/preferencias", headers=bearer(token(U1)))
    assert releido2.json()["provincia"] is None
    with _Session(db) as s:
        assert len(s.execute(_select(VistaRow)).scalars().all()) == 1  # la vista no se tocó


async def test_put_reemplaza_y_permite_quitar_zona(client, db):
    await client.put(
        "/api/v1/preferencias",
        json={"provincia": "Santa Fe", "ciudad": "Rosario", "tipos": ["folk"]},
        headers=bearer(token()),
    )
    r = await client.put(
        "/api/v1/preferencias",
        json={"provincia": None, "ciudad": None, "tipos": []},
        headers=bearer(token()),
    )
    assert r.json() == {"usuario_id": U1, "provincia": None, "ciudad": None, "tipos": []}


async def test_vistas_dedup_por_minuto_y_entre_usuarios(client, db, reloj_fijo):
    r1 = await client.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
    reloj_fijo.instante = AHORA.replace(second=55)
    r2 = await client.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
    reloj_fijo.instante = AHORA.replace(minute=31)
    r3 = await client.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
    r4 = await client.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token(U2)))

    assert {r.status_code for r in (r1, r2, r3, r4)} == {200}
    with Session(db) as s:
        filas = s.execute(select(VistaRow)).scalars().all()
    assert len(filas) == 3  # u1@15:30, u1@15:31, u2@15:31


async def test_vistas_nuevas_purgan_las_vencidas(client, db, reloj_fijo):
    with Session(db) as s, s.begin():
        s.add(
            VistaRow(
                usuario_id=U1,
                evento_id="e-viejo",
                minuto=AHORA - timedelta(days=31),
                vista_en=AHORA - timedelta(days=31),
            )
        )
    r = await client.post("/api/v1/vistas", json={"evento_id": "e-nuevo"}, headers=bearer(token()))
    assert r.status_code == 200
    with Session(db) as s:
        assert [f.evento_id for f in s.execute(select(VistaRow)).scalars().all()] == ["e-nuevo"]


def test_recientes_24h_y_purga_en_el_repo(db):
    with Session(db) as s, s.begin():
        s.add_all(
            [
                VistaRow(
                    usuario_id=U1,
                    evento_id="e-1",
                    minuto=AHORA - timedelta(hours=23),
                    vista_en=AHORA - timedelta(hours=23),
                ),
                VistaRow(
                    usuario_id=U1,
                    evento_id="e-2",
                    minuto=AHORA - timedelta(hours=25),
                    vista_en=AHORA - timedelta(hours=25),
                ),
                VistaRow(usuario_id=U2, evento_id="e-3", minuto=AHORA, vista_en=AHORA),
            ]
        )
    with Session(db) as s, s.begin():
        repo = SqlVistas(s)
        recientes = repo.recientes(U1, AHORA - timedelta(hours=24))
        assert [v.evento_id for v in recientes] == ["e-1"]
        assert repo.purgar_anteriores_a(AHORA - timedelta(days=30)) == 0
        assert repo.purgar_anteriores_a(AHORA - timedelta(hours=24)) == 1


async def test_motor_con_preferencias_y_vistas_reales_y_sin_sesion(client, db, container):
    """Motor contra la base real (preferencia y vista propias) con catalog/sales falsos."""
    from datetime import UTC, datetime, timedelta

    from fakes import ProveedorFalso, VentasFalsas, evento_fake

    from recommendations.application.motor import DependenciasMotor
    from recommendations.domain.eventos import CompraHistorial
    from recommendations.infrastructure.sql import SqlUnitOfWork

    ahora = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    venta = datetime(2026, 12, 1, tzinfo=UTC)
    jazz = evento_fake("e-jazz", nombre="Jazz LP", inicio=ahora + timedelta(days=5), inicio_venta=venta)
    rock = evento_fake(
        "e-rock",
        nombre="Rock LP",
        inicio=ahora + timedelta(days=6),
        inicio_venta=venta,
        tipo="concierto",
        owner_id="o-2",
    )
    container.__dict__["motor_deps"] = DependenciasMotor(
        uow=lambda: SqlUnitOfWork(db),
        reloj=_Reloj(ahora),
        proveedor=ProveedorFalso([jazz, rock]),
        ventas=VentasFalsas(historial=[CompraHistorial("e-ya", 1, ahora)], vendidos={"e-rock": 90, "e-jazz": 10}),
    )

    guardado = await client.put(
        "/api/v1/preferencias",
        json={"provincia": "Buenos Aires", "ciudad": "La Plata", "tipos": ["jazz"]},
        headers=bearer(token()),
    )
    assert guardado.status_code == 200
    vista = await client.post("/api/v1/vistas", json={"evento_id": "e-jazz"}, headers=bearer(token()))
    assert vista.status_code == 200

    r = await client.get("/api/v1/recommendations", headers=bearer(token()))
    assert r.status_code == 200, r.text
    bloques = {e["clave"]: e["recomendaciones"] for e in r.json()["estrategias"]}
    assert bloques["recomendados_para_vos"][0]["evento"]["id"] == "e-jazz"  # tipo guardado manda
    assert [x["evento"]["id"] for x in bloques["porque_viste"]] == ["e-rock"]  # similar a lo visto, sin repetirse

    anon = await client.get("/api/v1/recommendations")
    assert anon.status_code == 200
    assert anon.json()["estrategias"][0]["recomendaciones"][0]["evento"]["id"] == "e-rock"  # populares por ventas


class _Reloj:
    def __init__(self, instante):
        self.instante = instante

    def ahora(self):
        return self.instante


def _alembic(database_url: str, *args: str):
    import os
    import subprocess
    import sys

    from conftest import SERVICE_DIR

    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=SERVICE_DIR,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_migracion_en_el_schema_propio_y_modelos_coinciden(db, database_url):
    columnas = {c["name"] for c in inspect(db).get_columns("preferencia", schema="recommendations")}
    assert {"usuario_id", "provincia", "ciudad", "tipos", "creada_en", "actualizada_en"} <= columnas
    pk_vista = set(inspect(db).get_pk_constraint("vista", schema="recommendations")["constrained_columns"])
    assert pk_vista == {"usuario_id", "evento_id", "minuto"}
    with db.connect() as conn:
        assert conn.execute(text("SELECT current_schema()")).scalar() == "recommendations"
        assert conn.execute(text("SELECT count(*) FROM recommendations.alembic_version")).scalar() == 1

    r = _alembic(database_url, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_downgrade_y_upgrade_en_una_base_aparte(postgres):
    from conftest import run_migrations
    from sqlalchemy import create_engine

    from ticketera_dbtools import build_database_url, provision
    from ticketera_dbtools.provision import connect_admin

    admin_url = postgres.get_connection_url().replace("postgresql+psycopg://", "postgresql://")
    with connect_admin(admin_url) as conn:
        provision(conn, "recmig", "recmig")
    url = build_database_url(admin_url, "recmig", "recmig")
    assert run_migrations(url).returncode == 0
    engine = create_engine(url)
    try:
        r = _alembic(url, "downgrade", "base")
        assert r.returncode == 0, r.stdout + r.stderr
        assert set(inspect(engine).get_table_names(schema="recmig")) == {"alembic_version"} or not (
            {"preferencia", "vista"} & set(inspect(engine).get_table_names(schema="recmig"))
        )
        assert run_migrations(url).returncode == 0
        assert {"preferencia", "vista"} <= set(inspect(engine).get_table_names(schema="recmig"))
    finally:
        engine.dispose()
