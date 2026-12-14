"""UI de sectores: preview, validación, handlers, alta/edición y borrador (tarea 5.6)."""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from fakes import RepositorioEventosEnMemoria
from test_pages_owner_events import UI, cookie, estado_formulario, evento
from test_pages_owner_events import usar_container as usar_container

from catalog.domain.sector import CAPACIDAD_NUMERADO_MAX
from catalog.presentation.pages.owner_events import (
    FormularioEventoState,
    _operacion_de_url,
    _preview_de,
    _sector_estado,
    _sector_vacio_sugerido,
    _sector_vip_sugerido,
    _sectores_para_guardar,
    _vista_sector_de_evento,
)

FORMULARIO = {
    "nombre": "Concierto de primavera",
    "descripcion": "Una noche de jazz",
    "lugar": "Teatro Argentino",
    "direccion": "Av. Colón 1234",
    "ciudad": "La Plata",
    "provincia": "Buenos Aires",
    "fecha_inicio": "2027-12-15",
    "hora_inicio": "20:00",
    "fecha_fin": "2027-12-15",
    "hora_fin": "23:00",
    "inicio_venta": "2027-11-01T12:30",
    "tipo": "concierto",
}


def test_preview_numerada_limita_tres_filas_y_diez_asientos():
    vista = _preview_de(25, True)

    assert [fila["fila"] for fila in vista["filas"]] == ["A", "B", "C"]
    assert [len(fila["asientos"]) for fila in vista["filas"]] == [10, 10, 5]
    assert vista["cantidad_filas"] == 3
    assert vista["cantidad_asientos"] == 25
    assert vista["filas_adicionales"] == 0


def test_preview_general_vacia_y_capacidad_invalida_no_rompe():
    assert _preview_de(0, True)["filas"] == []
    assert _preview_de(500, False) == {
        "filas": [],
        "cantidad_filas": 0,
        "cantidad_asientos": 0,
        "filas_adicionales": 0,
    }


def test_preview_con_layout_variable():
    vista = _preview_de(25, True, 5)

    assert [len(fila["asientos"]) for fila in vista["filas"]] == [5, 5, 5]
    assert vista["cantidad_filas"] == 5
    assert vista["cantidad_asientos"] == 25


def test_preview_con_layout_invalido_no_rompe():
    assert _preview_de(25, True, 0)["filas"] == []


def test_sector_vip_sugerido_es_editable_y_se_omite_si_queda_vacio():
    vip = _sector_vip_sugerido()

    assert vip["nombre"] == "VIP" and vip["sugerido"] is True
    assert vip["es_numerado"] is True and vip["asientos_por_fila"] == "10"
    assert _sector_vacio_sugerido(vip) is True
    assert _sector_vacio_sugerido({**vip, "capacidad": "10"}) is False
    assert _sector_vacio_sugerido({**vip, "precio": "10"}) is False
    assert _sector_vacio_sugerido({**vip, "sugerido": False}) is False


def test_sectores_para_guardar_valida_conserva_orden_y_normaliza():
    datos, valido, vista = _sectores_para_guardar(
        [
            _sector_estado(nombre="VIP", capacidad="25", precio="1500"),
            _sector_estado(nombre="Campo", es_numerado=False, capacidad="500", precio="800.5"),
        ]
    )

    assert valido is True
    assert [(d.nombre, d.es_numerado, d.capacidad, d.asientos_por_fila, d.id) for d in datos] == [
        ("VIP", True, 25, 10, None),
        ("Campo", False, 500, None, None),
    ]
    assert [d.precio for d in datos] == [Decimal("1500"), Decimal("800.5")]
    assert [item["precio"] for item in vista] == ["1500.00", "800.50"]
    assert [item["cantidad_asientos"] for item in vista] == [25, 0]


def test_sectores_para_guardar_omite_el_vip_sugerido_vacio():
    datos, valido, vista = _sectores_para_guardar([_sector_vip_sugerido()])

    assert datos == [] and valido is True
    assert len(vista) == 1 and vista[0]["sugerido"] is True


def test_sectores_para_guardar_acepta_layout_variable():
    datos, valido, vista = _sectores_para_guardar(
        [_sector_estado(nombre="VIP", capacidad="25", precio="10", asientos_por_fila="5")]
    )

    assert valido is True and datos[0].asientos_por_fila == 5
    assert vista[0]["asientos_por_fila"] == "5"
    assert vista[0]["cantidad_filas"] == 5


def test_sectores_para_guardar_rechaza_layout_invalido():
    datos, valido, vista = _sectores_para_guardar(
        [_sector_estado(nombre="VIP", capacidad="25", precio="10", asientos_por_fila="101")]
    )

    assert valido is False and datos == []
    assert vista[0]["error"] == "Los asientos por fila deben ser un entero entre 1 y 100"


@pytest.mark.parametrize(
    "sector,error",
    [
        (_sector_estado(nombre="VIP", capacidad="abc", precio="10"), "Ingresá una capacidad entera mayor que cero"),
        (_sector_estado(nombre="VIP", capacidad="0", precio="10"), "La capacidad debe ser un entero mayor que cero"),
        (
            _sector_estado(nombre="VIP", capacidad="10", precio="NaN"),
            "El precio debe ser un Decimal finito no negativo",
        ),
        (_sector_estado(nombre="VIP", capacidad="10", precio="-1"), "El precio debe ser un Decimal finito no negativo"),
        (_sector_estado(nombre="   ", capacidad="10", precio="10"), "El nombre es obligatorio"),
        (
            _sector_estado(nombre="VIP", capacidad=str(CAPACIDAD_NUMERADO_MAX + 1), precio="10"),
            "La capacidad de un sector numerado no puede superar 10000",
        ),
    ],
)
def test_sectores_para_guardar_marca_el_error_sin_guardar(sector, error):
    datos, valido, vista = _sectores_para_guardar([sector])

    assert valido is False and datos == []
    assert vista[0]["error"] == error


def test_vista_sector_de_evento_expone_totales_y_preview():
    from catalog.domain.sector import Sector

    vista = _vista_sector_de_evento(
        Sector(
            id="s-1",
            nombre="Platea",
            es_numerado=True,
            capacidad=25,
            precio=Decimal("1500.5"),
            asientos_por_fila=8,
        )
    )

    assert vista["precio"] == "1500.50" and vista["capacidad"] == "25"
    assert vista["asientos_por_fila"] == "8"
    assert [fila["fila"] for fila in vista["filas"]] == ["A", "B", "C"]
    assert [len(fila["asientos"]) for fila in vista["filas"]] == [8, 8, 8]
    assert vista["cantidad_filas"] == 4 and vista["cantidad_asientos"] == 25


def test_handlers_agregan_actualizan_y_eliminan_con_preview():
    s = estado_formulario()
    s.sectores = [_sector_vip_sugerido()]

    FormularioEventoState.agregar_sector.fn(s)
    assert len(s.sectores) == 2

    FormularioEventoState.actualizar_sector.fn(s, 1, "nombre", "Campo")
    FormularioEventoState.actualizar_sector.fn(s, 1, "es_numerado", "general")
    FormularioEventoState.actualizar_sector.fn(s, 1, "capacidad", "500")
    FormularioEventoState.actualizar_sector.fn(s, 1, "precio", "800")
    assert s.sectores[1]["nombre"] == "Campo"
    assert s.sectores[1]["es_numerado"] is False
    assert s.sectores[1]["asientos_por_fila"] is None
    assert s.sectores[1]["filas"] == []

    FormularioEventoState.actualizar_sector.fn(s, 1, "es_numerado", "numerado")
    assert s.sectores[1]["asientos_por_fila"] == "10"
    assert s.sectores[1]["cantidad_asientos"] == 500

    FormularioEventoState.actualizar_sector.fn(s, 1, "asientos_por_fila", "4")
    assert s.sectores[1]["asientos_por_fila"] == "4"
    assert s.sectores[1]["cantidad_filas"] == 125

    FormularioEventoState.actualizar_sector.fn(s, 1, "asientos_por_fila", "")
    assert s.sectores[1]["filas"] == []

    antes = [dict(item) for item in s.sectores]
    FormularioEventoState.actualizar_sector.fn(s, 9, "nombre", "Fuera")
    FormularioEventoState.actualizar_sector.fn(s, 0, "desconocido", "x")
    assert s.sectores == antes

    FormularioEventoState.eliminar_sector.fn(s, 0)
    assert len(s.sectores) == 1 and s.sectores[0]["nombre"] == "Campo"
    FormularioEventoState.eliminar_sector.fn(s, 9)
    assert len(s.sectores) == 1


async def test_alta_guarda_los_sectores_del_formulario(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    s.sectores = [_sector_estado(nombre="VIP", capacidad="25", precio="1500")]

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is not None

    creado = repositorio.agregados[0]
    assert [(sector.nombre, sector.capacidad, sector.asientos_por_fila) for sector in creado.sectores] == [
        ("VIP", 25, 10)
    ]


async def test_alta_con_sector_invalido_no_guarda(usar_container):
    repositorio = RepositorioEventosEnMemoria()
    usar_container(repositorio)
    s = estado_formulario(cookie_header=cookie())
    await FormularioEventoState.on_load_nuevo.fn(s)
    s.sectores = [_sector_estado(nombre="VIP", capacidad="abc", precio="1500")]

    assert await FormularioEventoState.crear.fn(s, dict(FORMULARIO)) is None

    assert repositorio.agregados == []
    assert s.errores == {"sectores": "Revisá la configuración de sectores"}
    assert s.sectores[0]["error"]


async def test_edicion_reemplaza_sectores_y_conserva_el_id(usar_container):
    original = evento()
    repositorio = RepositorioEventosEnMemoria([original])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie())
    await FormularioEventoState.on_load_detalle.fn(s)
    s.sectores = [_sector_estado(sector_id="s-1", nombre="Platea renovada", capacidad="20", precio="1000")]

    assert await FormularioEventoState.guardar.fn(s, dict(FORMULARIO)) is not None

    guardado = repositorio._eventos[0]
    assert [(sector.id, sector.nombre, sector.capacidad) for sector in guardado.sectores] == [
        ("s-1", "Platea renovada", 20)
    ]


async def test_admin_no_envia_sectores_y_los_conserva(usar_container):
    ajeno = evento(owner_id="u-2")
    repositorio = RepositorioEventosEnMemoria([ajeno])
    usar_container(repositorio)
    s = estado_formulario(url=f"{UI}/owner/events/e-1", cookie_header=cookie(sub="u-admin", roles=("admin",)))
    await FormularioEventoState.on_load_detalle.fn(s)
    # Un admin puede ver los sectores, pero el submit no los envía.
    s.sectores = [_sector_estado(nombre="Intento admin", capacidad="5", precio="1")]

    await FormularioEventoState.guardar.fn(s, dict(FORMULARIO))

    assert [(sector.id, sector.nombre) for sector in repositorio._eventos[0].sectores] == [("s-1", "Platea")]


def test_puede_editar_sectores_segun_rol_y_estado():
    puede = FormularioEventoState.computed_vars["puede_editar_sectores"]._fget

    assert puede(SimpleNamespace(publicado=False, es_admin=False)) is True
    assert puede(SimpleNamespace(publicado=True, es_admin=False)) is False
    assert puede(SimpleNamespace(publicado=False, es_admin=True)) is False


def test_el_borrador_recupera_los_sectores_completos():
    s = estado_formulario()
    s.modo = "nuevo"
    s._usuario_autorizado = "u-1"
    s._operacion_autorizada = _operacion_de_url(s.router.url)
    s.sectores = [_sector_estado(nombre="VIP", capacidad="25", precio="1500")]

    FormularioEventoState._capturar_borrador(s, dict(FORMULARIO))
    FormularioEventoState._limpiar_formulario(s)
    assert s.sectores[0]["nombre"] == "VIP" and s.sectores[0]["capacidad"] == ""

    assert FormularioEventoState._restaurar_borrador(s, "u-1", s._operacion_autorizada) is True
    assert s.sectores == [_sector_estado(nombre="VIP", capacidad="25", precio="1500")]
