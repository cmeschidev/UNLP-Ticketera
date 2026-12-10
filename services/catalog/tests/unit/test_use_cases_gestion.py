"""Casos de uso de gestión: autorización, propiedad, transiciones y propagación de errores."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from fakes import RepositorioEventosEnMemoria

from catalog.application.errors import CatalogoNoDisponible, SinPermiso
from catalog.application.use_cases import (
    CrearEvento,
    EditarEvento,
    ListarEventosPropios,
    ObtenerEvento,
    PublicarEvento,
)
from catalog.domain.errors import (
    DatoInvalido,
    EventoNoEncontrado,
    EventoYaPublicado,
    PublicacionInvalida,
    SectorNoPertenece,
)
from catalog.domain.evento import MENSAJE_VENTA_ANTERIOR, ZONA_REFERENCIA, DatosEdicionEvento, Evento
from catalog.domain.repositories import ResultadoPublicacion
from catalog.domain.sector import DatosSector, Sector
from ticketera_auth import Principal, PrincipalKind, TokenSource

AHORA = datetime(2026, 11, 10, 12, 0, tzinfo=ZONA_REFERENCIA)
INICIO = datetime(2026, 12, 15, 20, 0, tzinfo=ZONA_REFERENCIA).astimezone(UTC)


def principal(user_id="o-1", roles=("event_owner",), *, kind=PrincipalKind.USUARIO):
    return Principal(
        user_id=user_id,
        roles=frozenset(roles),
        jti="j-1",
        source=TokenSource.HEADER,
        kind=kind,
    )


OWNER = principal()
ADMIN = principal("u-admin", ("admin",))
ADMIN_OWNER = principal("u-admin-owner", ("admin", "event_owner"))
SERVICIO = principal("svc:catalog", ("event_owner",), kind=PrincipalKind.SERVICIO)


def datos(**kwargs):
    values = {
        "nombre": "Concierto de primavera",
        "descripcion": "Una noche de jazz",
        "lugar": "Teatro Argentino",
        "direccion": "Av. Colón 1234",
        "fecha_inicio": date(2026, 12, 15),
        "hora_inicio": time(20, 0),
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
    }
    values.update(kwargs)
    return DatosEdicionEvento(**values)


def evento(**kwargs):
    values = {
        "id": "e-1",
        "nombre": "Concierto de primavera",
        "descripcion": "Una noche de jazz",
        "fecha_inicio": date(2026, 12, 15),
        "hora_inicio": time(20, 0),
        "lugar": "Teatro Argentino",
        "direccion": "Av. Colón 1234",
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
        "owner_id": "o-1",
        "publicado": False,
        "sectores": [
            Sector(
                id="s-1",
                nombre="Platea",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("1500.00"),
                asientos_por_fila=10,
            )
        ],
        "tipo": "concierto",
    }
    values.update(kwargs)
    return Evento(**values)


def ids(resultado):
    return [item.id for item in resultado.eventos]


# ---------------------------------------------------------------------------
# CrearEvento
# ---------------------------------------------------------------------------


def test_crear_evento_usa_la_identidad_del_token_y_normaliza():
    repositorio = RepositorioEventosEnMemoria()

    creado = CrearEvento(repositorio)(OWNER, datos(nombre="  Concierto  ", lugar="  Teatro  "))

    UUID(creado.id)
    assert len(creado.id) == 36
    assert creado.owner_id == "o-1" and creado.publicado is False and creado.sectores == []
    assert creado.nombre == "Concierto" and creado.lugar == "Teatro"
    assert repositorio.agregados[0].owner_id == "o-1" and repositorio.agregados[0].id == creado.id


@pytest.mark.parametrize("principal", [ADMIN, principal("u-1", ("customer",)), SERVICIO])
def test_crear_evento_rechaza_roles_no_autorizados(principal):
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(SinPermiso):
        CrearEvento(repositorio)(principal, datos())

    assert repositorio.agregados == []


def test_crear_evento_rechaza_inicio_venta_naive_sin_guardar():
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(DatoInvalido) as exc:
        CrearEvento(repositorio)(OWNER, datos(inicio_venta=datetime(2026, 11, 1)))

    assert exc.value.campo == "inicio_venta"
    assert repositorio.agregados == []


@pytest.mark.parametrize(
    "inicio_venta",
    [INICIO, INICIO + timedelta(hours=1)],
)
def test_crear_evento_rechaza_venta_igual_o_posterior_al_inicio(inicio_venta):
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(DatoInvalido) as exc:
        CrearEvento(repositorio)(OWNER, datos(inicio_venta=inicio_venta))

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR
    assert repositorio.agregados == []


# ---------------------------------------------------------------------------
# ListarEventosPropios
# ---------------------------------------------------------------------------


def test_listar_propios_incluye_ambos_estados_y_pagina():
    eventos = [
        evento(id="e-1", fecha_inicio=date(2026, 12, 15), publicado=True),
        evento(id="e-2", fecha_inicio=date(2026, 12, 16)),
        evento(id="e-3", fecha_inicio=date(2026, 12, 17)),
        evento(id="e-ajeno", fecha_inicio=date(2026, 12, 14), owner_id="o-2"),
    ]
    repositorio = RepositorioEventosEnMemoria(eventos)

    primera = ListarEventosPropios(repositorio)(OWNER, page=1, size=2)
    segunda = ListarEventosPropios(repositorio)(OWNER, page=2, size=2)

    assert ids(primera) == ["e-2", "e-3"] and primera.total == 3
    assert ids(segunda) == ["e-1"] and segunda.total == 3
    assert repositorio.llamadas_owner == [("o-1", 1, 2), ("o-1", 2, 2)]
    assert all(alcance == "o-1" for _, alcance, _ in repositorio.escrituras)


def test_listar_propios_normaliza_paginacion():
    repositorio = RepositorioEventosEnMemoria([evento()])

    resultado = ListarEventosPropios(repositorio)(ADMIN_OWNER, page=0, size=101)

    assert (resultado.page, resultado.size) == (1, 100)
    assert repositorio.llamadas_owner == [("u-admin-owner", 1, 100)]


@pytest.mark.parametrize("principal", [ADMIN, principal("u-1", ("customer",)), SERVICIO])
def test_listar_propios_rechaza_quien_no_es_owner(principal):
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(SinPermiso):
        ListarEventosPropios(repositorio)(principal)

    assert repositorio.llamadas_owner == []


# ---------------------------------------------------------------------------
# ObtenerEvento
# ---------------------------------------------------------------------------


def test_obtener_evento_propio_filtra_por_owner():
    repositorio = RepositorioEventosEnMemoria([evento()])

    assert ObtenerEvento(repositorio)(OWNER, "e-1").id == "e-1"
    assert repositorio.lecturas == [("e-1", "o-1")]


def test_obtener_evento_ajeno_para_owner_es_404():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    with pytest.raises(EventoNoEncontrado):
        ObtenerEvento(repositorio)(OWNER, "e-1")

    assert repositorio.lecturas == [("e-1", "o-1")]


def test_admin_obtiene_cualquier_evento_con_alcance_global():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    obtenido = ObtenerEvento(repositorio)(ADMIN, "e-1")

    assert obtenido.owner_id == "o-2"
    assert repositorio.lecturas == [("e-1", None)]


@pytest.mark.parametrize("principal", [principal("u-1", ("customer",)), SERVICIO])
def test_obtener_evento_rechaza_roles_no_autorizados_sin_consultar(principal):
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(SinPermiso):
        ObtenerEvento(repositorio)(principal, "e-1")

    assert repositorio.lecturas == []


def test_obtener_evento_inexistente_es_404():
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(EventoNoEncontrado):
        ObtenerEvento(repositorio)(ADMIN, "e-inexistente")


# ---------------------------------------------------------------------------
# EditarEvento
# ---------------------------------------------------------------------------


def test_editar_evento_propio_normaliza_y_conserva_identidad():
    repositorio = RepositorioEventosEnMemoria([evento()])

    editado = EditarEvento(repositorio)(OWNER, "e-1", datos(nombre="  Nuevo  ", direccion="  Calle 1  "))

    assert editado.id == "e-1" and editado.owner_id == "o-1" and editado.publicado is False
    assert editado.nombre == "Nuevo" and editado.direccion == "Calle 1"
    assert repositorio.datos_edicion[-1] == ("e-1", "o-1", datos(nombre="Nuevo", direccion="Calle 1"))


def test_admin_edita_borrador_ajeno_sin_cambiar_owner():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    editado = EditarEvento(repositorio)(ADMIN, "e-1", datos(nombre="Edición admin"))

    assert editado.owner_id == "o-2" and editado.nombre == "Edición admin"
    assert repositorio.datos_edicion == [("e-1", None, datos(nombre="Edición admin"))]


def test_editar_borrador_ajeno_para_owner_es_404_y_no_escribe():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    with pytest.raises(EventoNoEncontrado):
        EditarEvento(repositorio)(OWNER, "e-1", datos())

    assert repositorio.escrituras == []


def test_editar_publicado_es_409_y_no_escribe():
    repositorio = RepositorioEventosEnMemoria([evento(publicado=True)])

    with pytest.raises(EventoYaPublicado):
        EditarEvento(repositorio)(OWNER, "e-1", datos())

    assert repositorio.escrituras == []


def test_editar_rechaza_datos_invalidos_antes_de_escribir():
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(DatoInvalido) as exc:
        EditarEvento(repositorio)(OWNER, "e-1", datos(nombre="   "))

    assert exc.value.campo == "nombre"
    assert repositorio.escrituras == []


@pytest.mark.parametrize(
    "inicio_venta",
    [INICIO, INICIO + timedelta(hours=1)],
)
def test_editar_rechaza_venta_igual_o_posterior_al_inicio(inicio_venta):
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(DatoInvalido) as exc:
        EditarEvento(repositorio)(OWNER, "e-1", datos(inicio_venta=inicio_venta))

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR
    assert repositorio.escrituras == []


@pytest.mark.parametrize(
    "cambio,campo",
    [
        ({"inicio_venta": datetime(2026, 11, 1)}, "inicio_venta"),
        ({"fecha_inicio": "2026-12-15"}, "fecha_inicio"),
        ({"hora_inicio": "20:00"}, "hora_inicio"),
    ],
)
def test_editar_rechaza_tipos_invalidos(cambio, campo):
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(DatoInvalido) as exc:
        EditarEvento(repositorio)(OWNER, "e-1", datos(**cambio))

    assert exc.value.campo == campo
    assert repositorio.escrituras == []


def test_editar_si_la_update_no_afecta_filas_no_devuelve_exito():
    repositorio = RepositorioEventosEnMemoria([evento()])

    def publicar_antes_de_la_update(guardado):
        guardado.publicado = True

    repositorio.antes_editar = publicar_antes_de_la_update

    with pytest.raises(EventoYaPublicado):
        EditarEvento(repositorio)(OWNER, "e-1", datos(nombre="No guardado"))

    final = repositorio.obtener_por_id("e-1", None)
    assert final.publicado is True and final.nombre == "Concierto de primavera"


@pytest.mark.parametrize("principal", [principal("u-1", ("customer",)), SERVICIO])
def test_editar_rechaza_roles_no_autorizados_sin_consultar(principal):
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(SinPermiso):
        EditarEvento(repositorio)(principal, "e-1", datos())

    assert repositorio.lecturas == [] and repositorio.escrituras == []


# --- Sectores en alta y edición (change etapa2) ------------------------------------------


def datos_sector(**kwargs):
    values = {
        "nombre": "VIP",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("2000.00"),
        "asientos_por_fila": 10,
    }
    values.update(kwargs)
    return DatosSector(**values)


def test_crear_evento_con_sectores_los_persiste_en_la_misma_operacion():
    repositorio = RepositorioEventosEnMemoria()

    creado = CrearEvento(repositorio)(
        OWNER,
        datos(),
        [
            datos_sector(),
            datos_sector(nombre="Campo", es_numerado=False, capacidad=500, asientos_por_fila=None),
        ],
    )

    assert [sector.nombre for sector in creado.sectores] == ["VIP", "Campo"]
    assert [sector.nombre for sector in repositorio.agregados[0].sectores] == ["VIP", "Campo"]
    assert creado.sectores[0].asientos_por_fila == 10


def test_crear_evento_rechaza_un_layout_distinto_de_diez_sin_guardar():
    repositorio = RepositorioEventosEnMemoria()

    with pytest.raises(DatoInvalido) as exc:
        CrearEvento(repositorio)(OWNER, datos(), [datos_sector(asientos_por_fila=20)])

    assert exc.value.campo == "asientos_por_fila"
    assert repositorio.agregados == []


def test_crear_evento_permite_un_general_sin_asientos_por_fila():
    repositorio = RepositorioEventosEnMemoria()

    creado = CrearEvento(repositorio)(
        OWNER,
        datos(),
        [datos_sector(es_numerado=False, capacidad=500, asientos_por_fila=None)],
    )

    assert creado.sectores[0].es_numerado is False
    assert creado.sectores[0].asientos_por_fila is None


def test_editar_con_sectores_reemplaza_y_conserva_el_id():
    repositorio = RepositorioEventosEnMemoria([evento()])
    id_existente = evento().sectores[0].id

    editado = EditarEvento(repositorio)(
        OWNER,
        "e-1",
        datos(nombre="Editado"),
        [datos_sector(id=id_existente, nombre="Platea renovada")],
    )

    assert editado.nombre == "Editado"
    assert [(sector.id, sector.nombre) for sector in editado.sectores] == [(id_existente, "Platea renovada")]


def test_editar_sin_sectores_conserva_la_configuracion_actual():
    repositorio = RepositorioEventosEnMemoria([evento()])

    editado = EditarEvento(repositorio)(OWNER, "e-1", datos(nombre="Editado"))

    assert [sector.nombre for sector in editado.sectores] == ["Platea"]
    assert repositorio.datos_edicion[-1][0] == "e-1"


def test_editar_con_lista_vacia_elimina_los_sectores():
    repositorio = RepositorioEventosEnMemoria([evento()])

    editado = EditarEvento(repositorio)(OWNER, "e-1", datos(), [])

    assert editado.sectores == []


def test_editar_con_un_sector_ajeno_no_escribe():
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(SectorNoPertenece):
        EditarEvento(repositorio)(OWNER, "e-1", datos(), [datos_sector(id="s-ajeno")])

    assert repositorio.escrituras == []


def test_admin_con_sectores_recibe_403_y_no_escribe():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    with pytest.raises(SinPermiso):
        EditarEvento(repositorio)(ADMIN, "e-1", datos(), [datos_sector()])

    assert repositorio.escrituras == []


def test_admin_owner_solo_gestiona_sectores_de_sus_propios_eventos():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    with pytest.raises(SinPermiso):
        EditarEvento(repositorio)(ADMIN_OWNER, "e-1", datos(), [datos_sector()])

    assert repositorio.escrituras == []


def test_admin_sin_sectores_edita_metadatos_de_un_evento_ajeno():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    editado = EditarEvento(repositorio)(ADMIN, "e-1", datos(nombre="Edición admin"))

    assert editado.nombre == "Edición admin"
    assert [sector.nombre for sector in editado.sectores] == ["Platea"]


# ---------------------------------------------------------------------------
# PublicarEvento
# ---------------------------------------------------------------------------


def test_publicar_borrador_valido_devuelve_el_estado_actual():
    repositorio = RepositorioEventosEnMemoria([evento()])

    publicado = PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert publicado.publicado is True and publicado.owner_id == "o-1"
    assert repositorio.publicaciones_atomicas == [("e-1", "o-1")]
    assert repositorio.obtener_por_id("e-1", "o-1").publicado is True


def test_admin_publica_borrador_ajeno_con_alcance_global():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    publicado = PublicarEvento(repositorio, reloj=lambda: AHORA)(ADMIN, "e-1")

    assert publicado.owner_id == "o-2" and publicado.publicado is True
    assert repositorio.publicaciones_atomicas == [("e-1", None)]


def test_publicar_evento_ajeno_para_owner_es_404():
    repositorio = RepositorioEventosEnMemoria([evento(owner_id="o-2")])

    with pytest.raises(EventoNoEncontrado):
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert repositorio.publicaciones_atomicas == [("e-1", "o-1")]


@pytest.mark.parametrize("principal", [principal("u-1", ("customer",)), SERVICIO])
def test_publicar_rechaza_roles_no_autorizados(principal):
    repositorio = RepositorioEventosEnMemoria([evento()])

    with pytest.raises(SinPermiso):
        PublicarEvento(repositorio, reloj=lambda: AHORA)(principal, "e-1")

    assert repositorio.publicaciones_atomicas == []


@pytest.mark.parametrize(
    "cambio,campo",
    [
        ({"fecha_inicio": date(2026, 11, 9)}, "fecha_inicio"),
        ({"fecha_inicio": date(2026, 11, 10), "hora_inicio": time(11, 0)}, "hora_inicio"),
        ({"inicio_venta": datetime(2026, 12, 16, tzinfo=UTC)}, "inicio_venta"),
    ],
)
def test_publicar_rechaza_borrador_invalido(cambio, campo):
    repositorio = RepositorioEventosEnMemoria([evento(**cambio)])

    with pytest.raises(PublicacionInvalida) as exc:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert exc.value.campo == campo
    assert repositorio.obtener_por_id("e-1", None).publicado is False


def test_publicar_rechaza_nombre_vacio_en_borrador():
    repositorio = RepositorioEventosEnMemoria()
    borrador = evento()
    borrador.nombre = "   "
    repositorio.agregar(borrador)

    with pytest.raises(PublicacionInvalida) as exc:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert exc.value.campo == "nombre"
    assert repositorio.obtener_por_id("e-1", None).publicado is False


def test_publicar_rechaza_venta_exactamente_al_inicio():
    repositorio = RepositorioEventosEnMemoria([evento(inicio_venta=INICIO)])

    with pytest.raises(PublicacionInvalida) as exc:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert exc.value.campo == "inicio_venta"
    assert exc.value.mensaje == MENSAJE_VENTA_ANTERIOR
    assert repositorio.obtener_por_id("e-1", None).publicado is False


def test_publicar_acepta_venta_un_segundo_antes_del_inicio():
    venta = INICIO - timedelta(seconds=1)
    repositorio = RepositorioEventosEnMemoria([evento(inicio_venta=venta)])

    assert PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1").publicado is True


def test_publicar_rechaza_instante_exacto_del_inicio():
    repositorio = RepositorioEventosEnMemoria([evento(fecha_inicio=AHORA.date(), hora_inicio=time(12, 0))])

    with pytest.raises(PublicacionInvalida) as exc:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert exc.value.campo == "hora_inicio"


def test_publicar_rechaza_doble_publicacion_confirmada():
    repositorio = RepositorioEventosEnMemoria([evento()])
    repositorio.resultados_publicacion["e-1"] = ResultadoPublicacion.YA_PUBLICADO

    with pytest.raises(EventoYaPublicado):
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert repositorio.obtener_por_id("e-1", None).publicado is False


def test_publicar_valida_el_estado_que_efectivamente_persiste():
    repositorio = RepositorioEventosEnMemoria([evento()])

    def editar_antes_de_validar(guardado):
        guardado.inicio_venta = datetime(2026, 12, 16, tzinfo=UTC)

    repositorio.antes_validar = editar_antes_de_validar

    with pytest.raises(PublicacionInvalida) as exc:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1")

    assert exc.value.campo == "inicio_venta"
    assert repositorio.obtener_por_id("e-1", None).publicado is False


# ---------------------------------------------------------------------------
# Propagación de fallos
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("operacion", ["crear", "listar", "obtener", "editar", "publicar"])
def test_propaga_catalogo_no_disponible(operacion):
    error = CatalogoNoDisponible()
    repositorio = RepositorioEventosEnMemoria([evento()], error=error)
    casos = {
        "crear": lambda: CrearEvento(repositorio)(OWNER, datos()),
        "listar": lambda: ListarEventosPropios(repositorio)(OWNER),
        "obtener": lambda: ObtenerEvento(repositorio)(OWNER, "e-1"),
        "editar": lambda: EditarEvento(repositorio)(OWNER, "e-1", datos()),
        "publicar": lambda: PublicarEvento(repositorio, reloj=lambda: AHORA)(OWNER, "e-1"),
    }

    with pytest.raises(CatalogoNoDisponible) as exc:
        casos[operacion]()

    assert exc.value is error


def test_no_envuelve_excepciones_inesperadas():
    error = RuntimeError("fallo inesperado")
    repositorio = RepositorioEventosEnMemoria([evento()], error=error)

    with pytest.raises(RuntimeError) as exc:
        ObtenerEvento(repositorio)(OWNER, "e-1")

    assert exc.value is error
