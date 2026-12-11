"""La base rechaza por sí misma las escrituras que rompen las invariantes del inventario y de las
reservas."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration

EVENTO = "5001"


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
        asiento = conn.execute(text("SELECT id FROM inventario_asiento WHERE asiento_evento_id = '7001'")).scalar()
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
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(sql), params)


def test_sobreventa_de_un_sector(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_sector SET cantidad_reservada = cantidad_reservada + 1 WHERE id = :id",
        id=evento["general"],
    )
    with engine.connect() as conn:
        fila = conn.execute(
            text("SELECT cantidad_reservada, cantidad_vendida FROM inventario_sector WHERE id = :id"),
            {"id": evento["general"]},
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
    rechaza(engine, "UPDATE inventario_asiento SET estado = 'RESERVADO' WHERE asiento_evento_id = '7001'")


def test_asiento_reservado_sin_vencimiento(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = :r WHERE asiento_evento_id = '7001'",
        r=evento["reserva"],
    )


def test_reserva_en_un_asiento_disponible(engine, evento):
    rechaza(
        engine,
        "UPDATE inventario_asiento SET reserva_id = :r, retencion_vence_en = now() WHERE asiento_evento_id = '7001'",
        r=evento["reserva"],
    )


def test_asiento_reservado_valido(engine, evento):
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = :r,"
                " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = '7001'"
            ),
            {"r": evento["reserva"]},
        )


def test_estado_de_asiento_invalido(engine, evento):
    rechaza(engine, "UPDATE inventario_asiento SET estado = 'ROTO' WHERE asiento_evento_id = '7001'")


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
        " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = '7001'",
    )


def test_estado_de_reserva_desconocido(engine, evento):
    rechaza(engine, "UPDATE reserva SET estado = 'ABIERTA' WHERE id = :r", r=evento["reserva"])


def test_confirmada_en_solo_si_esta_confirmada(engine, evento):
    rechaza(engine, "UPDATE reserva SET confirmada_en = now() WHERE id = :r", r=evento["reserva"])
    rechaza(engine, "UPDATE reserva SET estado = 'CONFIRMADA' WHERE id = :r", r=evento["reserva"])


def test_vencimiento_anterior_a_la_creacion(engine, evento):
    rechaza(engine, "UPDATE reserva SET vence_en = creado_en WHERE id = :r", r=evento["reserva"])


def test_misma_clave_en_el_mismo_usuario(engine, evento):
    with pytest.raises(IntegrityError), engine.begin() as conn:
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
        k=CLAVE,
        e=EVENTO,
        u=USUARIO,
    )


# --- órdenes y tickets (etapa1-sales-checkout) ------------------------------------------------

K2 = uuid.UUID("66666666-6666-4666-8666-666666666666")


def insertar_orden(
    conn,
    reserva_id,
    *,
    usuario=USUARIO,
    clave=K2,
    estado="PENDIENTE",
    monto="100.00",
    moneda="ARS",
    intento=None,
    pagada=False,
):
    return conn.execute(
        text(
            "INSERT INTO orden (reserva_id, usuario_id, estado, monto_total, moneda, clave_idempotencia,"
            " hash_solicitud, intento_pago_id, creado_en, actualizado_en, pagada_en)"
            " VALUES (:r, :u, :estado, :m, :moneda, :k, 'h', :i, now(), now(), CASE WHEN :p THEN now() END)"
            " RETURNING id"
        ),
        {
            "r": reserva_id,
            "u": usuario,
            "estado": estado,
            "m": monto,
            "moneda": moneda,
            "k": clave,
            "i": intento,
            "p": pagada,
        },
    ).scalar()


def otra_reserva(engine) -> int:
    with engine.begin() as conn:
        return insertar_reserva(conn, USUARIO, uuid.uuid4())


def rechaza_orden(engine, reserva_id, **kw) -> None:
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_orden(conn, reserva_id, **kw)


def test_orden_valida(engine, evento):
    with engine.begin() as conn:
        assert insertar_orden(conn, evento["reserva"])
        assert insertar_orden(
            conn, insertar_reserva(conn, USUARIO, uuid.uuid4()), clave=uuid.uuid4(), estado="PAGADA", pagada=True
        )


def test_segunda_orden_de_la_misma_reserva(engine, evento):
    with engine.begin() as conn:
        insertar_orden(conn, evento["reserva"])
    rechaza_orden(engine, evento["reserva"], clave=uuid.uuid4())


def test_misma_clave_de_orden_en_el_mismo_usuario(engine, evento):
    with engine.begin() as conn:
        insertar_orden(conn, evento["reserva"])
    rechaza_orden(engine, otra_reserva(engine))


def test_misma_clave_de_orden_en_otro_usuario(engine, evento):
    with engine.begin() as conn:
        insertar_orden(conn, evento["reserva"])
        assert insertar_orden(conn, insertar_reserva(conn, USUARIO, uuid.uuid4()), usuario=uuid.uuid4())


def test_mismo_intento_en_dos_ordenes(engine, evento):
    with engine.begin() as conn:
        insertar_orden(conn, evento["reserva"], intento="int-1")
    rechaza_orden(engine, otra_reserva(engine), clave=uuid.uuid4(), intento="int-1")


@pytest.mark.parametrize(
    "cambio",
    [
        {"estado": "RARA"},
        {"monto": "0.00"},
        {"monto": "-1.00"},
        {"moneda": "USD"},
        {"estado": "PAGADA", "pagada": False},
        {"estado": "PENDIENTE", "pagada": True},
    ],
)
def test_orden_invalida(engine, evento, cambio):
    rechaza_orden(engine, evento["reserva"], **cambio)


def insertar_ticket(conn, orden_id, item_id, *, asiento=None, codigo=None, estado="VALIDO", precio="100.00"):
    return conn.execute(
        text(
            "INSERT INTO ticket (orden_id, item_reserva_id, evento_id, sector_evento_id, asiento_evento_id,"
            " usuario_id, codigo_ticket, estado, precio_pagado, creado_en, actualizado_en)"
            " VALUES (:o, :i, :e, 50012, :a, :u, :c, :estado, :p, now(), now()) RETURNING id"
        ),
        {
            "o": orden_id,
            "i": item_id,
            "e": EVENTO,
            "a": asiento,
            "u": USUARIO,
            "c": codigo or uuid.uuid4(),
            "estado": estado,
            "p": precio,
        },
    ).scalar()


@pytest.fixture
def orden_con_item(engine, evento):
    with engine.begin() as conn:
        orden_id = insertar_orden(conn, evento["reserva"])
        item_id = conn.execute(
            text(
                "INSERT INTO item_reserva (reserva_id, inventario_sector_id, cantidad, precio_unitario, creado_en)"
                " VALUES (:r, :s, 2, 100, now()) RETURNING id"
            ),
            {"r": evento["reserva"], "s": evento["general"]},
        ).scalar()
    return orden_id, item_id


def rechaza_ticket(engine, orden_con_item, **kw) -> None:
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_ticket(conn, *orden_con_item, **kw)


def test_tickets_generales_sin_asiento(engine, orden_con_item):
    with engine.begin() as conn:
        insertar_ticket(conn, *orden_con_item)
        insertar_ticket(conn, *orden_con_item)


def test_codigo_de_ticket_duplicado(engine, orden_con_item):
    codigo = uuid.uuid4()
    with engine.begin() as conn:
        insertar_ticket(conn, *orden_con_item, codigo=codigo)
    rechaza_ticket(engine, orden_con_item, codigo=codigo)


@pytest.mark.parametrize("estado_previo", ["VALIDO", "CANCELADO", "DEVUELTO"])
def test_asiento_vendido_dos_veces(engine, orden_con_item, estado_previo):
    with engine.begin() as conn:
        insertar_ticket(conn, *orden_con_item, asiento=7001, estado=estado_previo)
    rechaza_ticket(engine, orden_con_item, asiento=7001)


@pytest.mark.parametrize("cambio", [{"estado": "USADO"}, {"precio": "-1.00"}])
def test_ticket_invalido(engine, orden_con_item, cambio):
    rechaza_ticket(engine, orden_con_item, **cambio)


# --- comprador invitado (etapa2-sales-reserva-invitado) -------------------------------------------


@pytest.fixture
def invitado(engine, evento):
    """Un token de invitado; se borra después de las reservas del evento."""
    token_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO token_invitado (id, hash_token, creado_en, vence_en)"
                " VALUES (:i, :h, now(), now() + interval '1 day')"
            ),
            {"i": token_id, "h": uuid.uuid4().hex * 2},
        )
    yield token_id
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM reserva WHERE invitado_id = :i"), {"i": token_id})
        conn.execute(text("DELETE FROM token_invitado WHERE id = :i"), {"i": token_id})


def insertar_reserva_de(conn, usuario, invitado, clave):
    return conn.execute(
        text(
            "INSERT INTO reserva (evento_id, usuario_id, invitado_id, estado, vence_en, clave_idempotencia,"
            " hash_solicitud, creado_en, actualizado_en) VALUES (:e, :u, :i, 'PENDIENTE', now() + interval '10 minute',"
            " :k, 'h', now(), now()) RETURNING id"
        ),
        {"e": EVENTO, "u": usuario, "i": invitado, "k": clave},
    ).scalar()


def test_reserva_de_un_invitado(engine, invitado):
    with engine.begin() as conn:
        assert insertar_reserva_de(conn, None, invitado, CLAVE)  # la misma clave que la del usuario


def test_reserva_sin_dueno(engine, evento):
    with pytest.raises(IntegrityError, match="ck_reserva_un_dueno"), engine.begin() as conn:
        insertar_reserva_de(conn, None, None, uuid.uuid4())


def test_reserva_con_dos_duenos(engine, invitado):
    with pytest.raises(IntegrityError, match="ck_reserva_un_dueno"), engine.begin() as conn:
        insertar_reserva_de(conn, USUARIO, invitado, uuid.uuid4())


def test_misma_clave_en_el_mismo_invitado(engine, invitado):
    with engine.begin() as conn:
        insertar_reserva_de(conn, None, invitado, CLAVE)
    with pytest.raises(IntegrityError, match="uq_reserva_invitado_clave"), engine.begin() as conn:
        insertar_reserva_de(conn, None, invitado, CLAVE)


def test_reserva_de_un_invitado_inexistente(engine, evento):
    with pytest.raises(IntegrityError, match="fk_reserva_invitado"), engine.begin() as conn:
        insertar_reserva_de(conn, None, uuid.uuid4(), uuid.uuid4())


def test_hash_de_token_duplicado(engine, invitado):
    rechaza(
        engine,
        "INSERT INTO token_invitado (id, hash_token, creado_en, vence_en)"
        " SELECT gen_random_uuid(), hash_token, now(), now() + interval '1 day' FROM token_invitado WHERE id = :i",
        i=invitado,
    )


# --- órdenes y tickets de invitados, verificación del comprador (etapa2-sales-checkout-invitado) ---


def insertar_token(conn) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO token_invitado VALUES (gen_random_uuid(), md5(random()::text) || md5(random()::text), now(),"
            " now() + interval '1 day') RETURNING id"
        )
    ).scalar()


def insertar_orden_de_invitado(conn, reserva_id, invitado, *, clave=None, usuario=None, email="ana@example.com"):
    return conn.execute(
        text(
            "INSERT INTO orden (reserva_id, usuario_id, invitado_id, comprador_nombre, comprador_apellido,"
            " comprador_email, estado, monto_total, moneda, clave_idempotencia, hash_solicitud, creado_en,"
            " actualizado_en) VALUES (:r, :u, :i, 'Ana', 'Pérez', :email, 'PENDIENTE', 100, 'ARS', :k, 'h', now(),"
            " now()) RETURNING id"
        ),
        {"r": reserva_id, "u": usuario, "i": invitado, "email": email, "k": clave or uuid.uuid4()},
    ).scalar()


def test_orden_de_invitado_valida(engine, evento):
    with engine.begin() as conn:
        assert insertar_orden_de_invitado(conn, evento["reserva"], insertar_token(conn))


@pytest.mark.parametrize("caso", ["dos_duenos", "sin_dueno", "sin_email"])
def test_orden_de_invitado_invalida(engine, evento, caso):
    with pytest.raises(IntegrityError), engine.begin() as conn:
        token = insertar_token(conn)
        if caso == "dos_duenos":
            insertar_orden_de_invitado(conn, evento["reserva"], token, usuario=USUARIO)
        elif caso == "sin_dueno":
            insertar_orden_de_invitado(conn, evento["reserva"], None)
        else:
            insertar_orden_de_invitado(conn, evento["reserva"], token, email=None)


def test_misma_clave_de_orden_en_el_mismo_invitado(engine, evento):
    with engine.begin() as conn:
        token = insertar_token(conn)
        insertar_orden_de_invitado(conn, evento["reserva"], token, clave=K2)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_orden_de_invitado(conn, insertar_reserva(conn, USUARIO, uuid.uuid4()), token, clave=K2)


@pytest.mark.parametrize("caso", ["dos_duenos", "sin_dueno"])
def test_ticket_con_dos_duenos_o_sin_dueno(engine, orden_con_item, caso):
    with pytest.raises(IntegrityError), engine.begin() as conn:
        ticket = insertar_ticket(conn, *orden_con_item)
        if caso == "dos_duenos":
            conn.execute(
                text("UPDATE ticket SET invitado_id = :t WHERE id = :id"), {"t": insertar_token(conn), "id": ticket}
            )
        else:
            conn.execute(text("UPDATE ticket SET usuario_id = NULL WHERE id = :id"), {"id": ticket})


def insertar_verificacion(conn, reserva_id, *, intentos=0, hash_codigo=None, vence=False):
    conn.execute(
        text(
            "INSERT INTO verificacion_comprador (reserva_id, nombre, apellido, email, hash_codigo, codigo_vence_en,"
            " intentos_fallidos, actualizado_en) VALUES (:r, 'Ana', 'Pérez', 'ana@example.com', :h,"
            " CASE WHEN :v THEN now() END, :n, now())"
        ),
        {"r": reserva_id, "h": hash_codigo, "v": vence, "n": intentos},
    )


def test_verificacion_valida(engine, evento):
    with engine.begin() as conn:
        insertar_verificacion(conn, evento["reserva"], intentos=5, hash_codigo="a" * 64, vence=True)


@pytest.mark.parametrize(
    "cambio",
    [{"intentos": 6}, {"intentos": -1}, {"hash_codigo": "a" * 64, "vence": False}, {"vence": True}],
)
def test_verificacion_invalida(engine, evento, cambio):
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_verificacion(conn, evento["reserva"], **cambio)


# --- código de compra y envíos de confirmación (etapa2-sales-compra-confirmada, design D9) --------


def poner_codigo(conn, orden_id, hash_codigo):
    conn.execute(text("UPDATE orden SET codigo_compra_hash = :h WHERE id = :o"), {"h": hash_codigo, "o": orden_id})


def insertar_envio(conn, orden_id, canal="email", estado="PENDIENTE", enviado=False):
    conn.execute(
        text(
            "INSERT INTO envio_confirmacion (orden_id, canal, estado, intentos, proximo_intento_en, enviado_en,"
            " creado_en) VALUES (:o, :c, :e, 0, now(), CASE WHEN :env THEN now() END, now())"
        ),
        {"o": orden_id, "c": canal, "e": estado, "env": enviado},
    )


def test_codigo_de_compra_en_la_orden_de_un_invitado(engine, evento):
    with engine.begin() as conn:
        orden_id = insertar_orden_de_invitado(conn, evento["reserva"], insertar_token(conn))
        poner_codigo(conn, orden_id, "c" * 64)


def test_codigo_de_compra_repetido(engine, evento):
    with engine.begin() as conn:
        token = insertar_token(conn)
        poner_codigo(conn, insertar_orden_de_invitado(conn, evento["reserva"], token), "c" * 64)
        otra = insertar_orden_de_invitado(conn, insertar_reserva(conn, USUARIO, uuid.uuid4()), token)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        poner_codigo(conn, otra, "c" * 64)


def test_codigo_de_compra_en_la_orden_de_un_usuario(engine, evento):
    with engine.begin() as conn:
        orden_id = insertar_orden(conn, evento["reserva"])
    with pytest.raises(IntegrityError), engine.begin() as conn:
        poner_codigo(conn, orden_id, "c" * 64)


def test_envios_validos(engine, evento):
    with engine.begin() as conn:
        orden_id = insertar_orden(conn, evento["reserva"])
        insertar_envio(conn, orden_id, "email", "ENVIADO", enviado=True)
        insertar_envio(conn, orden_id, "sms", "FALLIDO")


def test_envio_repetido(engine, evento):
    with engine.begin() as conn:
        orden_id = insertar_orden(conn, evento["reserva"])
        insertar_envio(conn, orden_id)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_envio(conn, orden_id)


@pytest.mark.parametrize(
    "cambio",
    [{"canal": "whatsapp"}, {"estado": "PERDIDO"}, {"estado": "ENVIADO"}, {"estado": "PENDIENTE", "enviado": True}],
)
def test_envio_invalido(engine, evento, cambio):
    with engine.begin() as conn:
        orden_id = insertar_orden(conn, evento["reserva"])
    with pytest.raises(IntegrityError), engine.begin() as conn:
        insertar_envio(conn, orden_id, **cambio)
