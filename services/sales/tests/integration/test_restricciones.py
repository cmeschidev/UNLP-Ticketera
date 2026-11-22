"""La base rechaza por sí misma las escrituras que rompen las invariantes del inventario."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration

EVENTO = 5001


@pytest.fixture
def evento(engine):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": EVENTO})
        conn.execute(
            text(
                "INSERT INTO estado_venta_evento VALUES (:e, 'Test', :o, 'HABILITADO', now() + interval '10 day',"
                " now() + interval '11 day', now() - interval '1 day', now() + interval '9 day', now(), now())"
            ),
            {"e": EVENTO, "o": uuid.uuid4()},
        )
        general = conn.execute(
            text(
                "INSERT INTO inventario_sector (evento_id, sector_evento_id, nombre, tipo_sector, capacidad,"
                " cantidad_reservada, cantidad_vendida, precio, creado_en, actualizado_en)"
                " VALUES (:e, 50011, 'Campo', 'GENERAL', 10, 8, 2, 100, now(), now()) RETURNING id"
            ),
            {"e": EVENTO},
        ).scalar()
        numerado = conn.execute(
            text(
                "INSERT INTO inventario_sector (evento_id, sector_evento_id, nombre, tipo_sector, capacidad, precio,"
                " creado_en, actualizado_en) VALUES (:e, 50012, 'Platea', 'NUMERADO', 1, 100, now(), now()) RETURNING id"
            ),
            {"e": EVENTO},
        ).scalar()
        conn.execute(
            text(
                "INSERT INTO inventario_asiento (inventario_sector_id, asiento_evento_id, fila, numero, estado,"
                " creado_en, actualizado_en) VALUES (:s, 7001, 'A', 1, 'DISPONIBLE', now(), now())"
            ),
            {"s": numerado},
        )
    yield {"general": general, "numerado": numerado}
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": EVENTO})


def rechaza(engine, sql: str, **params) -> None:
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text(sql), params)


def test_sobreventa_de_un_sector(engine, evento):
    rechaza(engine, "UPDATE inventario_sector SET cantidad_reservada = cantidad_reservada + 1 WHERE id = :id", id=evento["general"])
    with engine.connect() as conn:
        fila = conn.execute(
            text("SELECT cantidad_reservada, cantidad_vendida FROM inventario_sector WHERE id = :id"), {"id": evento["general"]}
        ).one()
    assert tuple(fila) == (8, 2)


@pytest.mark.parametrize("columna", ["capacidad", "cantidad_reservada", "cantidad_vendida", "precio"])
def test_valores_negativos(engine, evento, columna):
    rechaza(engine, f"UPDATE inventario_sector SET {columna} = -1 WHERE id = :id", id=evento["numerado"])


def test_tipo_de_sector_invalido(engine, evento):
    rechaza(engine, "UPDATE inventario_sector SET tipo_sector = 'VIP' WHERE id = :id", id=evento["numerado"])


def test_sector_duplicado(engine, evento):
    rechaza(
        engine,
        "INSERT INTO inventario_sector (evento_id, sector_evento_id, nombre, tipo_sector, capacidad, precio, creado_en,"
        " actualizado_en) VALUES (:e, 50011, 'Otro', 'GENERAL', 1, 1, now(), now())",
        e=EVENTO,
    )


def test_asiento_duplicado(engine, evento):
    rechaza(
        engine,
        "INSERT INTO inventario_asiento (inventario_sector_id, asiento_evento_id, fila, numero, estado, creado_en,"
        " actualizado_en) VALUES (:s, 7001, 'B', 2, 'DISPONIBLE', now(), now())",
        s=evento["numerado"],
    )


def test_asiento_reservado_sin_reserva(engine, evento):
    rechaza(engine, "UPDATE inventario_asiento SET estado = 'RESERVADO' WHERE asiento_evento_id = 7001")


def test_asiento_reservado_sin_vencimiento(engine, evento):
    rechaza(engine, "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = 1 WHERE asiento_evento_id = 7001")


def test_reserva_en_un_asiento_disponible(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_asiento SET reserva_id = 1, retencion_vence_en = now() WHERE asiento_evento_id = 7001",
    )


def test_asiento_reservado_valido(engine, evento):
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = 1,"
                " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = 7001"
            )
        )


def test_estado_de_asiento_invalido(engine, evento):
    rechaza(engine, "UPDATE inventario_asiento SET estado = 'ROTO' WHERE asiento_evento_id = 7001")


@pytest.mark.parametrize(
    "cambio",
    [
        "ventas_hasta = inicia_en + interval '1 minute'",  # la venta termina después del inicio
        "finaliza_en = inicia_en",
        "ventas_desde = ventas_hasta",
        "estado = 'ABIERTO'",
    ],
)
def test_evento_incoherente(engine, evento, cambio):
    rechaza(engine, f"UPDATE estado_venta_evento SET {cambio} WHERE evento_id = :e", e=EVENTO)
