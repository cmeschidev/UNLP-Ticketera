"""La base rechaza por sí misma las escrituras que rompen las invariantes del inventario y de las
reservas."""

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
        reserva = insertar_reserva(conn, USUARIO, CLAVE)
        asiento = conn.execute(text("SELECT id FROM inventario_asiento WHERE asiento_evento_id = 7001")).scalar()
    yield {"general": general, "numerado": numerado, "reserva": reserva, "asiento": asiento}
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": EVENTO})


USUARIO = uuid.UUID("44444444-4444-4444-8444-444444444444")
CLAVE = uuid.UUID("55555555-5555-4555-8555-555555555555")


def insertar_reserva(conn, usuario, clave, estado="PENDIENTE"):
    return conn.execute(
        text(
            "INSERT INTO reserva (evento_id, usuario_id, estado, vence_en, clave_idempotencia, hash_solicitud,"
            " creado_en, actualizado_en) VALUES (:e, :u, :estado, now() + interval '10 minute', :k, 'h', now(), now())"
            " RETURNING id"
        ),
        {"e": EVENTO, "u": usuario, "k": clave, "estado": estado},
    ).scalar()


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
    rechaza(
        engine,
        "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = :r WHERE asiento_evento_id = 7001",
        r=evento["reserva"],
    )


def test_reserva_en_un_asiento_disponible(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_asiento SET reserva_id = :r, retencion_vence_en = now() WHERE asiento_evento_id = 7001",
        r=evento["reserva"],
    )


def test_asiento_reservado_valido(engine, evento):
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = :r,"
                " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = 7001"
            ),
            {"r": evento["reserva"]},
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


# --- Reservas ----------------------------------------------------------------------------------


def test_asiento_reservado_con_reserva_inexistente(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = 999999999,"
        " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = 7001",
    )


def test_estado_de_reserva_desconocido(engine, evento):
    rechaza(engine, "UPDATE reserva SET estado = 'ABIERTA' WHERE id = :r", r=evento["reserva"])


def test_confirmada_en_solo_si_esta_confirmada(engine, evento):
    rechaza(engine, "UPDATE reserva SET confirmada_en = now() WHERE id = :r", r=evento["reserva"])
    rechaza(engine, "UPDATE reserva SET estado = 'CONFIRMADA' WHERE id = :r", r=evento["reserva"])


def test_vencimiento_anterior_a_la_creacion(engine, evento):
    rechaza(engine, "UPDATE reserva SET vence_en = creado_en WHERE id = :r", r=evento["reserva"])


def test_misma_clave_en_el_mismo_usuario(engine, evento):
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            insertar_reserva(conn, USUARIO, CLAVE)


def test_misma_clave_en_otro_usuario(engine, evento):
    with engine.begin() as conn:
        assert insertar_reserva(conn, uuid.uuid4(), CLAVE)


def item(engine, evento, *, cantidad=1, asiento=True, sql_extra=""):
    rechaza(
        engine,
        "INSERT INTO item_reserva (reserva_id, inventario_sector_id, inventario_asiento_id, cantidad, precio_unitario,"
        " creado_en) VALUES (:r, :s, :a, :c, 100, now())" + sql_extra,
        r=evento["reserva"],
        s=evento["numerado"],
        a=evento["asiento"] if asiento else None,
        c=cantidad,
    )


def test_item_con_cantidad_cero(engine, evento):
    item(engine, evento, cantidad=0, asiento=False)


def test_item_con_asiento_y_cantidad_2(engine, evento):
    item(engine, evento, cantidad=2)


def test_item_con_precio_negativo(engine, evento):
    rechaza(
        engine,
        "INSERT INTO item_reserva (reserva_id, inventario_sector_id, cantidad, precio_unitario, creado_en)"
        " VALUES (:r, :s, 1, -1, now())",
        r=evento["reserva"],
        s=evento["general"],
    )


def test_mismo_asiento_dos_veces_en_una_reserva(engine, evento):
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO item_reserva (reserva_id, inventario_sector_id, inventario_asiento_id, cantidad,"
                " precio_unitario, creado_en) VALUES (:r, :s, :a, 1, 100, now())"
            ),
            {"r": evento["reserva"], "s": evento["numerado"], "a": evento["asiento"]},
        )
    item(engine, evento)


def test_varios_items_generales_en_una_reserva(engine, evento):
    # El unique (reserva_id, inventario_asiento_id) admite varios NULL: los ítems generales.
    with engine.begin() as conn:
        for _ in range(2):
            conn.execute(
                text(
                    "INSERT INTO item_reserva (reserva_id, inventario_sector_id, cantidad, precio_unitario, creado_en)"
                    " VALUES (:r, :s, 2, 100, now())"
                ),
                {"r": evento["reserva"], "s": evento["general"]},
            )


def test_resultado_de_intento_desconocido(engine, evento):
    rechaza(
        engine,
        "INSERT INTO intento_reserva (clave_idempotencia, evento_id, usuario_id, resultado, creado_en)"
        " VALUES (:k, :e, :u, 'RARO', now())",
        k=CLAVE, e=EVENTO, u=USUARIO,
    )
