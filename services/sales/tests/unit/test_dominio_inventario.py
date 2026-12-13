"""Dominio del inventario: value objects, validación del contrato, agregado y conciliador."""

import ast
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fabricas import AHORA, config, reprogramar, sector_general, sector_numerado

from sales.domain.configuracion import AsientoConfig, DatosDescriptivos, SectorConfig
from sales.domain.errores import ConfiguracionInmutable, ConfiguracionInvalida
from sales.domain.inventario import ConciliadorDeInventario, InventarioDeEvento, Resultado, SectorInventario
from sales.domain.valores import EstadoVenta, Precio, TipoSector, VentanaDeVentas

conciliar = ConciliadorDeInventario.conciliar


# --- value objects ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"), [("15000", "15000.00"), (100.005, "100.01"), ("0", "0.00"), (Decimal("8000.5"), "8000.50")]
)
def test_precio_con_dos_decimales(entrada, esperado):
    assert str(Precio.de(entrada)) == esperado


@pytest.mark.parametrize("entrada", ["-1", "abc", "NaN", "Infinity"])
def test_precio_invalido(entrada):
    with pytest.raises(ConfiguracionInvalida):
        Precio.de(entrada)


def test_ventana_de_ventas_desde_inclusive_hasta_exclusivo():
    v = VentanaDeVentas(AHORA, AHORA + timedelta(days=1))
    assert v.contiene(AHORA)
    assert v.contiene(AHORA + timedelta(hours=23))
    assert not v.contiene(AHORA + timedelta(days=1))
    assert not v.contiene(AHORA - timedelta(seconds=1))


def test_ventana_de_ventas_incoherente():
    with pytest.raises(ConfiguracionInvalida):
        VentanaDeVentas(AHORA, AHORA)


@pytest.mark.parametrize(
    ("catalog", "local"),
    [
        ("publicado", EstadoVenta.HABILITADO),
        ("PUBLICADO", EstadoVenta.HABILITADO),
        ("suspendido", EstadoVenta.SUSPENDIDO),
        ("cancelado", EstadoVenta.CANCELADO),
        ("borrador", EstadoVenta.PENDIENTE),
        ("otro-estado", EstadoVenta.PENDIENTE),
        ("", EstadoVenta.PENDIENTE),
    ],
)
def test_estado_desde_catalog(catalog, local):
    assert EstadoVenta.desde_catalog(catalog) is local


# --- validación del contrato ---------------------------------------------------------------


def test_configuracion_valida():
    c = config()
    assert len(c.sectores) == 2 and c.cantidad_asientos == 10


def test_capacidad_que_no_coincide_con_los_asientos():
    s = sector_numerado()
    with pytest.raises(ConfiguracionInvalida, match="capacidad"):
        SectorConfig(s.sector_evento_id, s.nombre, TipoSector.NUMERADO, 12, s.precio, s.asientos)


def test_venta_que_termina_despues_del_inicio():
    c = config()
    with pytest.raises(ConfiguracionInvalida, match="ventas_hasta"):
        replace(c, ventas=VentanaDeVentas(c.ventas.desde, c.inicia_en + timedelta(minutes=1)))


def test_evento_que_termina_antes_de_empezar():
    c = config()
    with pytest.raises(ConfiguracionInvalida, match="inicia_en"):
        replace(c, finaliza_en=c.inicia_en)


def test_capacidad_negativa():
    with pytest.raises(ConfiguracionInvalida, match="capacidad"):
        SectorConfig("12", "Campo", TipoSector.GENERAL, -1, Precio.de("1"))


def test_tipo_de_sector_desconocido():
    with pytest.raises(ConfiguracionInvalida, match="tipo"):
        SectorConfig("12", "Campo", "VIP", 10, Precio.de("1"))  # type: ignore[arg-type]


def test_sector_general_con_asientos():
    with pytest.raises(ConfiguracionInvalida, match="general"):
        SectorConfig("12", "Campo", TipoSector.GENERAL, 1, Precio.de("1"), (AsientoConfig("1", "A", 1),))


def test_sectores_repetidos():
    with pytest.raises(ConfiguracionInvalida, match="sector_evento_id"):
        config(sectores=(sector_general(12), sector_general(12)))


def test_asientos_repetidos_entre_sectores():
    a = sector_numerado(11, filas="A", por_fila=2)
    b = SectorConfig("13", "Pullman", TipoSector.NUMERADO, 2, Precio.de("1"), a.asientos)
    with pytest.raises(ConfiguracionInvalida, match="asiento_evento_id"):
        config(sectores=(a, b))


def test_misma_fila_y_numero_en_un_sector():
    dup = (AsientoConfig("1", "A", 1), AsientoConfig("2", "A", 1))
    with pytest.raises(ConfiguracionInvalida, match="fila"):
        SectorConfig("11", "Platea", TipoSector.NUMERADO, 2, Precio.de("1"), dup)


@pytest.mark.parametrize("evento_id", [101, "", "x" * 37, "e 1", "e/1", True, None])
def test_id_invalido(evento_id):
    with pytest.raises(ConfiguracionInvalida, match="evento_id"):
        replace(config(), evento_id=evento_id)


def test_fechas_sin_zona_horaria():
    c = config()
    with pytest.raises(ConfiguracionInvalida, match="zona horaria"):
        replace(c, inicia_en=c.inicia_en.replace(tzinfo=None))


def test_nombre_vacio():
    with pytest.raises(ConfiguracionInvalida, match="nombre"):
        replace(config(), nombre="  ")


@pytest.mark.parametrize("owner", ["", "  ", "x" * 65, None])
def test_owner_invalido(owner):
    with pytest.raises(ConfiguracionInvalida, match="owner_id"):
        replace(config(), owner_id=owner)


@pytest.mark.parametrize("owner", ["o-1", "11111111-1111-4111-8111-111111111111", "x" * 64])
def test_owner_de_texto(owner):
    assert replace(config(), owner_id=owner).owner_id == owner


@pytest.mark.parametrize("valor", ["e-1", "s_2", "900001", "3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d", "x" * 36])
def test_id_de_catalog_valido(valor):
    assert replace(config(), evento_id=valor).evento_id == valor


# --- agregado ------------------------------------------------------------------------------


def test_inventario_inicial_desde_la_configuracion():
    inv = InventarioDeEvento.desde_configuracion(config())
    platea, campo = inv.sectores
    assert platea.disponibles == 10 and len(platea.asientos) == 10
    assert all(a.estado == "DISPONIBLE" for a in platea.asientos)
    assert campo.disponibles == 200 and campo.asientos == ()
    assert inv.cantidad_asientos == 10


def test_disponibles_con_reservas_y_ventas():
    s = SectorInventario(
        12, "Campo", TipoSector.GENERAL, 200, Precio.de("1"), cantidad_reservada=30, cantidad_vendida=70
    )
    assert s.disponibles == 100


def test_a_la_venta():
    inv = InventarioDeEvento.desde_configuracion(config())
    assert inv.a_la_venta(AHORA)
    assert not inv.a_la_venta(inv.ventas.hasta)  # límite exclusivo
    assert not inv.a_la_venta(inv.ventas.desde - timedelta(seconds=1))  # todavía no empezó
    assert not replace(inv, estado=EstadoVenta.CANCELADO).a_la_venta(AHORA)
    assert not replace(inv, estado=EstadoVenta.SUSPENDIDO).a_la_venta(AHORA)


def test_cierre_fijo_una_hora_antes_del_inicio():
    inv = InventarioDeEvento.desde_configuracion(config())
    cierre = inv.inicia_en - timedelta(hours=1)

    assert inv.cierra_venta_en == cierre
    assert inv.a_la_venta(cierre - timedelta(seconds=1))
    assert not inv.a_la_venta(cierre)  # límite exclusivo del cierre fijo
    assert not inv.a_la_venta(inv.inicia_en - timedelta(minutes=30))
    assert not inv.a_la_venta(inv.inicia_en)


# --- conciliador ---------------------------------------------------------------------------


def test_evento_nuevo_se_crea():
    assert conciliar(None, config()) is Resultado.CREADO


def test_misma_configuracion_sin_cambios():
    c = config()
    assert conciliar(InventarioDeEvento.desde_configuracion(c), c) is Resultado.SIN_CAMBIOS


def test_reprogramacion_actualiza():
    c = config()
    assert conciliar(InventarioDeEvento.desde_configuracion(c), reprogramar(c, 7)) is Resultado.ACTUALIZADO


def test_misma_fecha_en_otra_zona_horaria_sin_cambios():
    from datetime import timezone

    c = config()
    ar = timezone(timedelta(hours=-3))
    otra = replace(
        c,
        inicia_en=c.inicia_en.astimezone(ar),
        finaliza_en=c.finaliza_en.astimezone(ar),
        ventas=VentanaDeVentas(c.ventas.desde.astimezone(ar), c.ventas.hasta.astimezone(ar)),
    )
    assert conciliar(InventarioDeEvento.desde_configuracion(c), otra) is Resultado.SIN_CAMBIOS


@pytest.mark.parametrize("estado", [EstadoVenta.CANCELADO, EstadoVenta.SUSPENDIDO, EstadoVenta.PENDIENTE])
def test_cambio_de_estado_actualiza(estado):
    c = config()
    assert conciliar(InventarioDeEvento.desde_configuracion(c), replace(c, estado=estado)) is Resultado.ACTUALIZADO


def test_cambio_de_nombre_u_owner_actualiza():
    c = config()
    inv = InventarioDeEvento.desde_configuracion(c)
    assert conciliar(inv, replace(c, nombre="Otro nombre")) is Resultado.ACTUALIZADO
    assert conciliar(inv, replace(c, owner_id="o-2")) is Resultado.ACTUALIZADO


def test_cambio_de_nombre_de_sector_actualiza():
    c = config()
    platea, campo = c.sectores
    nuevo = replace(c, sectores=(platea, replace(campo, nombre="Campo VIP")))
    assert conciliar(InventarioDeEvento.desde_configuracion(c), nuevo) is Resultado.ACTUALIZADO


def test_cambio_de_lugar_o_imagen_actualiza_sin_tocar_el_inventario():
    c = replace(config(), descriptivos=DatosDescriptivos("Teatro Argentino", None, "eventos/e1.webp"))
    inv = InventarioDeEvento.desde_configuracion(c)
    assert conciliar(inv, c) is Resultado.SIN_CAMBIOS
    assert conciliar(inv, replace(c, descriptivos=DatosDescriptivos("Sala Ópera", None, "eventos/e1.webp"))) is (
        Resultado.ACTUALIZADO
    )
    assert conciliar(inv, replace(c, descriptivos=DatosDescriptivos("Teatro Argentino"))) is Resultado.ACTUALIZADO


def test_catalog_sin_descriptivos_conserva_los_guardados():
    guardado = replace(config(), descriptivos=DatosDescriptivos("Teatro Argentino", "eventos/h.jpg", None))
    inv = InventarioDeEvento.desde_configuracion(guardado)
    assert conciliar(inv, replace(guardado, descriptivos=None)) is Resultado.SIN_CAMBIOS


def test_descartadas_no_cuentan_al_comparar():
    assert DatosDescriptivos("A", descartadas=("imagen_hero",)) == DatosDescriptivos("A")


def test_precio_cambiado_es_inmutable():
    c = config()
    platea, campo = c.sectores
    nuevo = replace(c, sectores=(platea, replace(campo, precio=Precio.de("9000"))))
    with pytest.raises(ConfiguracionInmutable):
        conciliar(InventarioDeEvento.desde_configuracion(c), nuevo)


def test_sector_nuevo_es_inmutable():
    c = config()
    nuevo = replace(c, sectores=(*c.sectores, sector_general(999)))
    with pytest.raises(ConfiguracionInmutable):
        conciliar(InventarioDeEvento.desde_configuracion(c), nuevo)


def test_sector_quitado_es_inmutable():
    c = config()
    with pytest.raises(ConfiguracionInmutable):
        conciliar(InventarioDeEvento.desde_configuracion(c), replace(c, sectores=c.sectores[:1]))


def test_capacidad_o_asiento_cambiado_es_inmutable():
    c = config()
    platea, campo = c.sectores
    inv = InventarioDeEvento.desde_configuracion(c)
    with pytest.raises(ConfiguracionInmutable):
        conciliar(inv, replace(c, sectores=(platea, replace(campo, capacidad=201))))
    otro = (AsientoConfig(platea.asientos[0].asiento_evento_id, "Z", 99), *platea.asientos[1:])
    with pytest.raises(ConfiguracionInmutable):
        conciliar(inv, replace(c, sectores=(replace(platea, asientos=otro), campo)))


# --- pureza del dominio --------------------------------------------------------------------

PROHIBIDOS = {"reflex", "sqlmodel", "sqlalchemy", "httpx", "redis", "fastapi", "pybreaker", "tenacity"}


def test_el_dominio_no_depende_de_infraestructura():
    dominio = Path(__file__).resolve().parents[2] / "sales" / "domain"
    for archivo in dominio.glob("*.py"):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                nombres = [a.name for a in nodo.names]
            elif isinstance(nodo, ast.ImportFrom):
                nombres = [nodo.module or ""]
            else:
                continue
            for nombre in nombres:
                assert nombre.split(".")[0] not in PROHIBIDOS, f"{archivo.name} importa {nombre}"


def test_la_pureza_cubre_el_dominio_de_reservas():
    dominio = Path(__file__).resolve().parents[2] / "sales" / "domain"
    revisados = {a.name for a in dominio.glob("*.py")}
    assert {"reservas.py", "puertos.py", "errores.py", "valores.py"} <= revisados
