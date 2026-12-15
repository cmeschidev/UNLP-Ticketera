"""Invariantes de `Evento`/`Sector`, filtro de publicados y precio mínimo."""

from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from catalog.domain.errors import (
    DatoInvalido,
    EventoYaPublicado,
    PublicacionInvalida,
    SectorDuplicado,
    SectorNoPertenece,
)
from catalog.domain.evento import (
    DESCRIPCION_MAX,
    MENSAJE_FIN_INCOMPLETO,
    MENSAJE_FIN_POSTERIOR,
    MENSAJE_VENTA_ANTERIOR,
    ZONA_REFERENCIA,
    DatosEdicionEvento,
    Evento,
    normalizar_texto_obligatorio,
)
from catalog.domain.sector import DatosSector, Sector

FECHA = date(2026, 12, 15)
HORA = time(20, 0)
VENTA = datetime(2026, 11, 1, tzinfo=UTC)


def sector(**kwargs):
    datos = {
        "id": "s-1",
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("100.00"),
        "asientos_por_fila": 10,
    }
    datos.update(kwargs)
    return Sector(**datos)


def evento(**kwargs):
    datos = {
        "id": "e-1",
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "fecha_inicio": FECHA,
        "hora_inicio": HORA,
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": VENTA,
        "owner_id": "o-1",
        "publicado": True,
        "sectores": [sector()],
        "tipo": "concierto",
    }
    datos.update(kwargs)
    return Evento(**datos)


def test_evento_con_localidad_normaliza_y_conserva():
    e = evento(ciudad="  La Plata  ", provincia="Buenos Aires")
    assert e.ciudad == "La Plata" and e.provincia == "Buenos Aires"
    assert evento(ciudad="").ciudad is None
    assert evento(provincia="   ").provincia is None


@pytest.mark.parametrize("campo", ["ciudad", "provincia"])
def test_evento_con_localidad_demasiado_larga(campo):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: "x" * 101})
    assert exc.value.campo == campo


def test_sector_valido_normaliza_y_conserva_valores():
    s = sector(nombre="  Platea Este  ", precio=Decimal("150.50"))

    assert s.id == "s-1" and s.nombre == "Platea Este"
    assert s.es_numerado is True and s.capacidad == 100
    assert s.precio == Decimal("150.50")


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101, 123, None])
def test_sector_con_nombre_invalido(nombre):
    with pytest.raises(DatoInvalido) as exc:
        sector(nombre=nombre)
    assert exc.value.campo == "nombre"


@pytest.mark.parametrize("capacidad", [0, -1, "10", 1.5, True])
def test_sector_con_capacidad_invalida(capacidad):
    with pytest.raises(DatoInvalido) as exc:
        sector(capacidad=capacidad)
    assert exc.value.campo == "capacidad"


@pytest.mark.parametrize("precio", [Decimal("-0.01"), Decimal("NaN"), Decimal("Infinity"), 100, 10.0, "100.00"])
def test_sector_con_precio_invalido(precio):
    with pytest.raises(DatoInvalido) as exc:
        sector(precio=precio)
    assert exc.value.campo == "precio"


def test_sector_acepta_precio_cero():
    assert sector(precio=Decimal("0.00")).precio == Decimal("0.00")


def test_evento_valido_normaliza_textos():
    e = evento(
        nombre="  Concierto  ",
        lugar="  Teatro  ",
        direccion="  Calle 1  ",
        descripcion="  Una descripción  ",
    )

    assert e.nombre == "Concierto" and e.lugar == "Teatro"
    assert e.direccion == "Calle 1" and e.descripcion == "Una descripción"
    assert e.esta_publicado() is True


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("nombre", ""),
        ("nombre", "x" * 201),
        ("lugar", "   "),
        ("lugar", "x" * 201),
        ("direccion", "x" * 301),
        ("direccion", 123),
    ],
)
def test_evento_con_texto_invalido(campo, valor):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: valor})
    assert exc.value.campo == campo


@pytest.mark.parametrize("campo", ["id", "owner_id"])
def test_evento_con_identificador_invalido(campo):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: "   "})
    assert exc.value.campo == campo


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("fecha_inicio", "2026-12-15"),
        ("hora_inicio", "20:00:00"),
        ("inicio_venta", date(2026, 11, 1)),
        ("publicado", 1),
        ("sectores", "no-lista"),
    ],
)
def test_evento_con_tipo_invalido(campo, valor):
    with pytest.raises(DatoInvalido) as exc:
        evento(**{campo: valor})
    assert exc.value.campo == campo


def test_evento_rechaza_elemento_que_no_es_sector():
    with pytest.raises(DatoInvalido) as exc:
        evento(sectores=["s-1"])
    assert exc.value.campo == "sectores"


def test_evento_con_fecha_pasada_es_valido():
    e = evento(fecha_inicio=date(2020, 1, 1), inicio_venta=datetime(2019, 1, 1, tzinfo=UTC))

    assert e.fecha_inicio == date(2020, 1, 1)
    assert e.esta_publicado() is True


def test_evento_no_compara_inicio_venta_con_fecha_inicio():
    e = evento(inicio_venta=datetime(2027, 1, 1, tzinfo=UTC))

    assert e.inicio_venta.year == 2027
    assert e.fecha_inicio == FECHA


@pytest.mark.parametrize("publicado,esperado", [(True, True), (False, False)])
def test_esta_publicado(publicado, esperado):
    assert evento(publicado=publicado).esta_publicado() is esperado


def test_precio_desde_es_el_minimo_de_los_sectores():
    e = evento(
        sectores=[
            sector(id="s-1", precio=Decimal("150.00")),
            sector(id="s-2", precio=Decimal("100.50")),
        ]
    )

    assert e.precio_desde == Decimal("100.50")


def test_precio_desde_con_un_sector():
    assert evento(sectores=[sector(precio=Decimal("80.00"))]).precio_desde == Decimal("80.00")


def test_precio_desde_sin_sectores_es_none():
    assert evento(sectores=[]).precio_desde is None


def test_sectores_con_nombre_repetido_son_validos():
    e = evento(
        sectores=[
            sector(id="s-1", nombre="Platea", precio=Decimal("120.00")),
            sector(id="s-2", nombre="Platea", precio=Decimal("90.00")),
        ]
    )

    assert [s.id for s in e.sectores] == ["s-1", "s-2"]
    assert e.precio_desde == Decimal("90.00")


# ---------------------------------------------------------------------------
# Gestión de eventos: dominio del primer PR (sin casos de uso ni API).
# ---------------------------------------------------------------------------

AHORA = datetime(2026, 11, 23, 12, 0, tzinfo=ZONA_REFERENCIA)


def datos_creacion(**kwargs):
    datos = {
        "nombre": "Concierto de primavera",
        "descripcion": "Una noche de jazz",
        "lugar": "Teatro Argentino",
        "direccion": "Av. Colón 1234",
        "fecha_inicio": date(2026, 12, 15),
        "hora_inicio": time(20, 0),
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
        "owner_id": "o-1",
        "tipo": "concierto",
    }
    datos.update(kwargs)
    return datos


def datos_edicion(**kwargs):
    datos = {
        "nombre": "Nuevo nombre",
        "descripcion": "Nueva descripción",
        "lugar": "Nueva sala",
        "direccion": "Nueva calle 1",
        "fecha_inicio": date(2026, 12, 16),
        "hora_inicio": time(21, 0),
        "inicio_venta": datetime(2026, 11, 2, tzinfo=UTC),
    }
    datos.update(kwargs)
    return DatosEdicionEvento(**datos)


def datos_sector(**kwargs):
    datos = {
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("100.00"),
        "asientos_por_fila": 10,
    }
    datos.update(kwargs)
    return DatosSector(**datos)


def test_crear_borrador_genera_identidad_y_estado_inicial():
    e = Evento.crear_borrador(**datos_creacion())

    assert len(e.id) == 36
    assert UUID(e.id).version == 4
    assert e.owner_id == "o-1"
    assert e.publicado is False
    assert e.sectores == []


def test_crear_borrador_rechaza_inicio_venta_naive():
    with pytest.raises(DatoInvalido) as exc:
        Evento.crear_borrador(**datos_creacion(inicio_venta=datetime(2026, 11, 1)))

    assert exc.value.campo == "inicio_venta"


def test_editar_basico_rechaza_inicio_venta_naive():
    e = evento(publicado=False)
    inicio_original = e.inicio_venta

    with pytest.raises(DatoInvalido) as exc:
        e.editar_basico(datos_edicion(inicio_venta=datetime(2026, 11, 2)))

    assert exc.value.campo == "inicio_venta"
    assert e.inicio_venta == inicio_original


def test_editar_basico_actualiza_campos_y_conserva_identidad():
    e = evento(publicado=False)
    id_original = e.id
    owner_original = e.owner_id
    sectores_originales = e.sectores

    e.editar_basico(datos_edicion())

    assert e.nombre == "Nuevo nombre"
    assert e.descripcion == "Nueva descripción"
    assert e.lugar == "Nueva sala"
    assert e.direccion == "Nueva calle 1"
    assert e.fecha_inicio == date(2026, 12, 16)
    assert e.hora_inicio == time(21, 0)
    assert e.inicio_venta == datetime(2026, 11, 2, tzinfo=UTC)
    assert e.id == id_original
    assert e.owner_id == owner_original
    assert e.publicado is False
    assert e.sectores is sectores_originales


def test_editar_basico_rechaza_evento_publicado():
    with pytest.raises(EventoYaPublicado):
        evento().editar_basico(datos_edicion())


def test_editar_basico_no_deja_estado_parcial_si_falla_una_validacion():
    e = evento(publicado=False)

    with pytest.raises(DatoInvalido) as exc:
        e.editar_basico(datos_edicion(nombre="", lugar="Sala válida"))

    assert exc.value.campo == "nombre"
    assert e.nombre == "Concierto de primavera"
    assert e.lugar == "Teatro Argentino"


# ---------------------------------------------------------------------------
# Fin del evento: opcional por compatibilidad, completo y posterior al inicio.
# ---------------------------------------------------------------------------


def test_crear_borrador_sin_fin_conserva_la_compatibilidad():
    e = Evento.crear_borrador(**datos_creacion())

    assert e.fecha_fin is None and e.hora_fin is None


def test_crear_borrador_acepta_un_fin_posterior_al_inicio():
    e = Evento.crear_borrador(**datos_creacion(fecha_fin=date(2026, 12, 15), hora_fin=time(23, 0)))

    assert e.fecha_fin == date(2026, 12, 15)
    assert e.hora_fin == time(23, 0)


@pytest.mark.parametrize(
    "cambios",
    [
        {"fecha_fin": date(2026, 12, 15)},
        {"hora_fin": time(23, 0)},
    ],
)
def test_crear_borrador_rechaza_un_fin_incompleto(cambios):
    with pytest.raises(DatoInvalido) as exc:
        Evento.crear_borrador(**datos_creacion(**cambios))

    assert exc.value.campo == "fecha_fin"
    assert exc.value.mensaje == MENSAJE_FIN_INCOMPLETO


@pytest.mark.parametrize(
    "fecha_fin,hora_fin",
    [
        (date(2026, 12, 15), time(20, 0)),
        (date(2026, 12, 15), time(19, 59, 59)),
        (date(2026, 12, 14), time(23, 0)),
    ],
)
def test_crear_borrador_rechaza_un_fin_no_posterior(fecha_fin, hora_fin):
    with pytest.raises(DatoInvalido) as exc:
        Evento.crear_borrador(**datos_creacion(fecha_fin=fecha_fin, hora_fin=hora_fin))

    assert exc.value.campo == "hora_fin"
    assert exc.value.mensaje == MENSAJE_FIN_POSTERIOR


def test_editar_basico_actualiza_y_quita_el_fin():
    e = evento(publicado=False, fecha_fin=date(2026, 12, 15), hora_fin=time(23, 0))

    e.editar_basico(datos_edicion(fecha_fin=date(2026, 12, 17), hora_fin=time(1, 0)))
    assert (e.fecha_fin, e.hora_fin) == (date(2026, 12, 17), time(1, 0))

    e.editar_basico(datos_edicion())
    assert e.fecha_fin is None and e.hora_fin is None


def test_editar_basico_no_muta_el_fin_si_la_validacion_falla():
    e = evento(publicado=False, fecha_fin=date(2026, 12, 15), hora_fin=time(23, 0))

    with pytest.raises(DatoInvalido):
        e.editar_basico(datos_edicion(fecha_fin=date(2026, 12, 16), hora_fin=time(20, 30)))

    assert (e.fecha_fin, e.hora_fin) == (date(2026, 12, 15), time(23, 0))


def test_validar_publicacion_acepta_fecha_y_hora_futura():
    e = Evento.crear_borrador(
        **datos_creacion(
            fecha_inicio=date(2026, 11, 23),
            hora_inicio=time(14, 0),
            inicio_venta=datetime(2026, 11, 23, 16, tzinfo=UTC),
            sectores=[datos_sector()],
        )
    )

    e.validar_publicacion(ahora=AHORA)


@pytest.mark.parametrize(
    "cambios,campo",
    [
        ({"fecha_inicio": date(2026, 11, 22)}, "fecha_inicio"),
        (
            {
                "fecha_inicio": date(2026, 11, 23),
                "hora_inicio": time(10, 0),
                "inicio_venta": datetime(2026, 11, 23, 12, tzinfo=UTC),
            },
            "hora_inicio",
        ),
        (
            {
                "fecha_inicio": date(2026, 11, 23),
                "hora_inicio": time(12, 0),
                "inicio_venta": datetime(2026, 11, 23, 14, tzinfo=UTC),
            },
            "hora_inicio",
        ),
        (
            {
                "fecha_inicio": date(2026, 11, 23),
                "hora_inicio": time(20, 0),
                "inicio_venta": datetime(2026, 11, 24, 0, tzinfo=UTC),
            },
            "inicio_venta",
        ),
    ],
)
def test_validar_publicacion_rechaza_instante_invalido(cambios, campo):
    e = Evento.crear_borrador(**{**datos_creacion(**cambios), "inicio_venta": VENTA, "sectores": [datos_sector()]})
    if "inicio_venta" in cambios:
        object.__setattr__(e, "inicio_venta", cambios["inicio_venta"])

    with pytest.raises(PublicacionInvalida) as exc:
        e.validar_publicacion(ahora=AHORA)

    assert exc.value.campo == campo


@pytest.mark.parametrize(
    "venta",
    [
        datetime(2026, 11, 23, 23, tzinfo=UTC),
        datetime(2026, 11, 23, 23, 0, 1, tzinfo=UTC),
    ],
)
def test_crear_borrador_rechaza_venta_igual_o_posterior_al_inicio(venta):
    with pytest.raises(DatoInvalido) as exc:
        Evento.crear_borrador(
            **datos_creacion(
                fecha_inicio=date(2026, 11, 23),
                hora_inicio=time(20, 0),
                inicio_venta=venta,
            )
        )

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR


@pytest.mark.parametrize(
    "venta",
    [
        datetime(2026, 11, 23, 23, tzinfo=UTC),
        datetime(2026, 11, 23, 23, 0, 1, tzinfo=UTC),
    ],
)
def test_validar_publicacion_rechaza_venta_igual_o_posterior_al_inicio(venta):
    e = Evento.crear_borrador(
        **datos_creacion(
            fecha_inicio=date(2026, 11, 23),
            hora_inicio=time(20, 0),
            inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
            sectores=[datos_sector()],
        )
    )
    object.__setattr__(e, "inicio_venta", venta)

    with pytest.raises(PublicacionInvalida) as exc:
        e.validar_publicacion(ahora=AHORA)

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR


def test_validar_publicacion_acepta_venta_un_segundo_antes_del_inicio():
    e = Evento.crear_borrador(
        **datos_creacion(
            fecha_inicio=date(2026, 11, 23),
            hora_inicio=time(20, 0),
            inicio_venta=datetime(2026, 11, 23, 22, 59, 59, tzinfo=UTC),
            sectores=[datos_sector()],
        )
    )

    e.validar_publicacion(ahora=AHORA)


@pytest.mark.parametrize(
    "venta",
    [
        datetime(2026, 12, 17, tzinfo=UTC),
        datetime(2026, 12, 17, 1, tzinfo=UTC),
    ],
)
def test_editar_basico_rechaza_venta_igual_o_posterior_al_inicio(venta):
    e = evento(publicado=False)

    with pytest.raises(DatoInvalido) as exc:
        e.editar_basico(datos_edicion(inicio_venta=venta))

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR
    assert e.fecha_inicio == FECHA and e.inicio_venta == VENTA


def test_validar_publicacion_rechaza_texto_vacio():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    object.__setattr__(e, "nombre", "   ")

    with pytest.raises(PublicacionInvalida) as exc:
        e.validar_publicacion(ahora=AHORA)

    assert exc.value.campo == "nombre"


def test_publicar_sin_sectores_es_invalido():
    e = Evento.crear_borrador(**datos_creacion())

    with pytest.raises(PublicacionInvalida) as exc:
        e.publicar(ahora=AHORA)

    assert exc.value.campo == "sectores"
    assert e.publicado is False


def test_publicar_con_sectores_cambia_estado_una_sola_vez():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))

    e.publicar(ahora=AHORA)

    assert e.publicado is True
    assert len(e.sectores) == 1

    with pytest.raises(EventoYaPublicado):
        e.publicar(ahora=AHORA)


def test_validar_publicacion_rechaza_hora_inexistente_por_cambio_de_horario(monkeypatch):
    monkeypatch.setattr("catalog.domain.evento.ZONA_REFERENCIA", ZoneInfo("America/New_York"))
    e = Evento.crear_borrador(
        **datos_creacion(
            fecha_inicio=date(2026, 3, 8),
            hora_inicio=time(2, 30),
            inicio_venta=datetime(2026, 3, 8, 7, tzinfo=UTC),
            sectores=[datos_sector()],
        )
    )

    with pytest.raises(PublicacionInvalida) as exc:
        e.validar_publicacion()

    assert exc.value.campo == "hora_inicio"


def test_validar_publicacion_usa_primera_ocurrencia_en_hora_ambigua(monkeypatch):
    monkeypatch.setattr("catalog.domain.evento.ZONA_REFERENCIA", ZoneInfo("America/New_York"))
    e = Evento.crear_borrador(
        **datos_creacion(
            fecha_inicio=date(2026, 11, 1),
            hora_inicio=time(1, 30),
            inicio_venta=datetime(2026, 11, 1, 5, tzinfo=UTC),
            sectores=[datos_sector()],
        )
    )

    e.validar_publicacion(ahora=datetime(2026, 10, 31, 12, tzinfo=UTC))


# --- Gestión de sectores del agregado (change etapa2) ------------------------------------


def test_crear_borrador_con_sectores_genera_ids_y_conserva_los_datos():
    e = Evento.crear_borrador(
        **datos_creacion(
            sectores=[
                datos_sector(nombre="VIP", precio=Decimal("2000.00")),
                datos_sector(nombre="Campo", es_numerado=False, capacidad=500, asientos_por_fila=None),
            ]
        )
    )

    assert [sector.nombre for sector in e.sectores] == ["VIP", "Campo"]
    assert all(len(sector.id) == 36 and UUID(sector.id).version == 4 for sector in e.sectores)
    assert e.sectores[0].asientos_por_fila == 10
    assert e.sectores[1].asientos_por_fila is None


def test_reemplazar_sectores_conserva_los_ids_existentes_y_elimina_los_omitidos():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector(nombre="VIP")]))
    id_existente = e.sectores[0].id

    e.reemplazar_sectores(
        [
            datos_sector(id=id_existente, nombre="VIP renombrado", capacidad=50),
            datos_sector(nombre="Nuevo"),
        ]
    )

    assert [sector.id for sector in e.sectores][0] == id_existente
    assert [sector.nombre for sector in e.sectores] == ["VIP renombrado", "Nuevo"]
    assert e.sectores[0].capacidad == 50


def test_reemplazar_sectores_con_lista_vacia_los_elimina():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))

    e.reemplazar_sectores([])

    assert e.sectores == []


def test_reemplazar_sectores_rechaza_ids_duplicados_sin_mutar():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    id_existente = e.sectores[0].id
    originales = list(e.sectores)

    with pytest.raises(SectorDuplicado) as exc:
        e.reemplazar_sectores(
            [
                datos_sector(id=id_existente, nombre="Uno"),
                datos_sector(id=id_existente, nombre="Dos"),
            ]
        )

    assert exc.value.campo == "sectores"
    assert e.sectores == originales


def test_reemplazar_sectores_rechaza_un_id_ajeno_sin_mutar():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    originales = list(e.sectores)

    with pytest.raises(SectorNoPertenece) as exc:
        e.reemplazar_sectores([datos_sector(id="s-de-otro-evento")])

    assert exc.value.campo == "sectores"
    assert e.sectores == originales


def test_reemplazar_sectores_rechaza_entradas_que_no_son_datos_de_sector():
    e = Evento.crear_borrador(**datos_creacion())
    originales = list(e.sectores)

    with pytest.raises(DatoInvalido) as exc:
        e.reemplazar_sectores(["s-1"])

    assert exc.value.campo == "sectores"
    assert e.sectores == originales


def test_reemplazar_sectores_rechaza_una_lista_invalida_sin_mutar():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    originales = list(e.sectores)

    with pytest.raises(DatoInvalido) as exc:
        e.reemplazar_sectores("no-es-lista")

    assert exc.value.campo == "sectores"
    assert e.sectores == originales


def test_reemplazar_sectores_rechaza_un_sector_con_datos_invalidos_sin_mutar():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    originales = list(e.sectores)

    with pytest.raises(DatoInvalido) as exc:
        e.reemplazar_sectores([datos_sector(capacidad=0)])

    assert exc.value.campo == "capacidad"
    assert e.sectores == originales


def test_reemplazar_sectores_rechaza_un_evento_publicado():
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    object.__setattr__(e, "publicado", True)

    with pytest.raises(EventoYaPublicado):
        e.reemplazar_sectores([datos_sector(nombre="Nuevo")])

    assert len(e.sectores) == 1


# --- Validación de contenido compartida (tarea 8.4) ---------------------------------------


def test_normalizar_texto_obligatorio_recorta_y_normaliza_nfc():
    assert normalizar_texto_obligatorio("  Concierto de jazz  ", "nombre", 200) == "Concierto de jazz"
    assert normalizar_texto_obligatorio("caf\u0065\u0301", "lugar", 200) == "caf\u00e9"


@pytest.mark.parametrize(
    "valor",
    ["", "   ", "---", "!!!", "a\x00b", "a\x01b", "x" * 201],
)
def test_normalizar_texto_obligatorio_rechaza_valor_invalido(valor):
    with pytest.raises(DatoInvalido) as exc:
        normalizar_texto_obligatorio(valor, "nombre", 200)

    assert exc.value.campo == "nombre"


def test_normalizar_texto_obligatorio_acepta_unicode_puntuacion_y_saltos_en_descripcion():
    texto = "Una noche, con acentos y apóstrofo's\nSegunda línea"

    assert normalizar_texto_obligatorio(texto, "descripcion", DESCRIPCION_MAX, permitir_saltos=True) == texto


def test_normalizar_texto_obligatorio_rechaza_saltos_en_otros_campos():
    with pytest.raises(DatoInvalido) as exc:
        normalizar_texto_obligatorio("Calle 1\nCalle 2", "direccion", 300)

    assert exc.value.campo == "direccion"


@pytest.mark.parametrize("campo", ["descripcion", "direccion"])
def test_crear_borrador_exige_descripcion_y_direccion(campo):
    with pytest.raises(DatoInvalido) as exc:
        Evento.crear_borrador(**datos_creacion(**{campo: None}))

    assert exc.value.campo == campo


@pytest.mark.parametrize("campo,valor", [("descripcion", "---"), ("direccion", "\x00")])
def test_editar_basico_valida_contenido_de_texto(campo, valor):
    e = Evento.crear_borrador(**datos_creacion())

    with pytest.raises(DatoInvalido) as exc:
        e.editar_basico(datos_edicion(**{campo: valor}))

    assert exc.value.campo == campo


@pytest.mark.parametrize("campo,valor", [("descripcion", "\x00"), ("direccion", "###")])
def test_validar_publicacion_valida_el_contenido_almacenado(campo, valor):
    e = Evento.crear_borrador(**datos_creacion(sectores=[datos_sector()]))
    object.__setattr__(e, campo, valor)

    with pytest.raises(PublicacionInvalida) as exc:
        e.validar_publicacion(ahora=AHORA)

    assert exc.value.campo == campo
