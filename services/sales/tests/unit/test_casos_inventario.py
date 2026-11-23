"""Casos de uso del inventario con fakes de catalog y del repositorio (sin base ni red)."""

import copy
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta

import pytest
from fabricas import AHORA, OWNER, config, reprogramar

from sales.application.inventario import ConsultarDisponibilidad, SembrarEventoDemo, SincronizarInventario
from sales.domain.demo import DEMO_EVENTO_ID
from sales.domain.errores import (
    CatalogoNoDisponible,
    CatalogoRechazo,
    ConfiguracionInmutable,
    ConfiguracionInvalida,
    EventoNoEncontrado,
)
from sales.domain.inventario import InventarioDeEvento, Resultado
from sales.domain.valores import EstadoVenta, Precio


class Reloj:
    def __init__(self, ahora=AHORA):
        self.momento = ahora

    def ahora(self):
        return self.momento


class RepoMemoria:
    def __init__(self, datos):
        self.datos = datos
        self.bloqueados: list[int] = []

    def bloquear_evento(self, evento_id):
        self.bloqueados.append(evento_id)

    def obtener(self, evento_id):
        return self.datos.get(evento_id)

    def crear(self, config, ahora):
        if config.evento_id in self.datos:
            return False
        self.datos[config.evento_id] = InventarioDeEvento.desde_configuracion(config)
        return True

    def actualizar(self, config, ahora):
        actual = self.datos[config.evento_id]
        nombres = {s.sector_evento_id: s.nombre for s in config.sectores}
        self.datos[config.evento_id] = replace(
            actual,
            nombre=config.nombre,
            owner_id=config.owner_id,
            estado=config.estado,
            inicia_en=config.inicia_en,
            finaliza_en=config.finaliza_en,
            ventas=config.ventas,
            sectores=tuple(replace(s, nombre=nombres[s.sector_evento_id]) for s in actual.sectores),
        )


class Base:
    """Base en memoria: cada transacción trabaja sobre una copia y la confirma solo si termina bien."""

    def __init__(self):
        self.datos: dict[int, InventarioDeEvento] = {}
        self.transacciones = 0

    @contextmanager
    def __call__(self):
        copia = copy.deepcopy(self.datos)
        repo = RepoMemoria(copia)
        yield repo
        self.datos = copia
        self.transacciones += 1


class Catalogo:
    def __init__(self, respuesta):
        self.respuesta = respuesta
        self.llamadas = 0

    def obtener_configuracion(self, evento_id):
        self.llamadas += 1
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return self.respuesta


@pytest.fixture
def base():
    return Base()


def sincronizar(base, respuesta, evento_id="101"):
    return SincronizarInventario(base, Reloj()).ejecutar(evento_id, Catalogo(respuesta))


# --- SincronizarInventario -----------------------------------------------------------------


def test_primera_sincronizacion_crea_el_evento(base):
    r = sincronizar(base, config())
    assert (r.resultado, r.estado, r.sectores, r.asientos) == (Resultado.CREADO, EstadoVenta.HABILITADO, 2, 10)
    assert base.datos["101"].sectores[1].disponibles == 200


def test_notificacion_repetida_sin_cambios(base):
    sincronizar(base, config())
    antes = copy.deepcopy(base.datos)
    assert sincronizar(base, config()).resultado is Resultado.SIN_CAMBIOS
    assert base.datos == antes


def test_reprogramacion_actualiza_fechas(base):
    sincronizar(base, config())
    nueva = reprogramar(config(), 3)
    assert sincronizar(base, nueva).resultado is Resultado.ACTUALIZADO
    assert base.datos["101"].inicia_en == nueva.inicia_en
    assert len(base.datos["101"].sectores[0].asientos) == 10


def test_cancelacion(base):
    sincronizar(base, config())
    r = sincronizar(base, replace(config(), estado=EstadoVenta.CANCELADO))
    assert r.resultado is Resultado.ACTUALIZADO and base.datos["101"].estado is EstadoVenta.CANCELADO


def test_configuracion_inmutable_no_cambia_nada(base):
    sincronizar(base, config())
    antes = copy.deepcopy(base.datos)
    platea, campo = config().sectores
    cambiada = replace(reprogramar(config(), 1), sectores=(platea, replace(campo, precio=Precio.de("9000"))))
    with pytest.raises(ConfiguracionInmutable):
        sincronizar(base, cambiada)
    assert base.datos == antes  # tampoco aplicó la reprogramación


@pytest.mark.parametrize(
    "error",
    [ConfiguracionInvalida("x"), EventoNoEncontrado("x"), CatalogoNoDisponible("x"), CatalogoRechazo("x")],
)
def test_errores_de_catalog_con_evento_nuevo_no_crean_filas(base, error):
    with pytest.raises(type(error)):
        sincronizar(base, error)
    assert base.datos == {} and base.transacciones == 0


def test_catalog_caido_con_evento_conocido_lo_deja_igual(base):
    sincronizar(base, config())
    antes = copy.deepcopy(base.datos)
    with pytest.raises(CatalogoNoDisponible):
        sincronizar(base, CatalogoNoDisponible("caído"))
    assert base.datos == antes and base.datos["101"].estado is EstadoVenta.HABILITADO


def test_falla_en_la_segunda_pagina_no_escribe(base):
    # El adaptador HTTP junta todas las páginas antes de devolver: si una falla, no hay configuración.
    with pytest.raises(CatalogoNoDisponible):
        sincronizar(base, CatalogoNoDisponible("página 2 falló"))
    assert "101" not in base.datos


def test_toma_el_lock_antes_de_consultar_a_catalog(base):
    orden = []

    class RepoQueAnota(RepoMemoria):
        def bloquear_evento(self, evento_id):
            orden.append("lock")

    class CatalogoQueAnota(Catalogo):
        def obtener_configuracion(self, evento_id):
            orden.append("catalog")
            return super().obtener_configuracion(evento_id)

    @contextmanager
    def uow():
        yield RepoQueAnota({})

    SincronizarInventario(uow, Reloj()).ejecutar("101", CatalogoQueAnota(config()))
    assert orden == ["lock", "catalog"]


# --- ConsultarDisponibilidad ---------------------------------------------------------------


def disponibilidad(base, momento=AHORA, evento_id="101"):
    return ConsultarDisponibilidad(base, Reloj(momento)).ejecutar(evento_id)


def test_disponibilidad_con_reservados_y_vendidos(base):
    sincronizar(base, config())
    inv = base.datos["101"]
    platea, campo = inv.sectores
    base.datos["101"] = replace(inv, sectores=(platea, replace(campo, cantidad_reservada=30, cantidad_vendida=70)))
    d = disponibilidad(base)
    assert d.a_la_venta is True
    assert [s.disponibles for s in d.inventario.sectores] == [10, 100]


def test_venta_no_iniciada(base):
    sincronizar(base, config())
    d = disponibilidad(base, AHORA - timedelta(days=2))
    assert d.a_la_venta is False and len(d.inventario.sectores) == 2


def test_limite_exclusivo(base):
    sincronizar(base, config())
    assert disponibilidad(base, config().ventas.hasta).a_la_venta is False


def test_evento_cancelado_informa_disponibilidad(base):
    sincronizar(base, replace(config(), estado=EstadoVenta.CANCELADO))
    d = disponibilidad(base)
    assert d.a_la_venta is False and d.inventario.estado is EstadoVenta.CANCELADO


def test_evento_inexistente(base):
    with pytest.raises(EventoNoEncontrado):
        disponibilidad(base, evento_id=999)


# --- SembrarEventoDemo ---------------------------------------------------------------------


def test_sembrar_crea_el_evento_demo(base):
    assert SembrarEventoDemo(base, OWNER, Reloj()).ejecutar() is True
    demo = base.datos[DEMO_EVENTO_ID]
    platea, campo = demo.sectores
    assert (platea.nombre, platea.capacidad, len(platea.asientos)) == ("Platea", 50, 50)
    assert (campo.nombre, campo.capacidad) == ("Campo", 200)
    assert demo.a_la_venta(AHORA) and demo.owner_id == str(OWNER)
    assert {a.fila for a in platea.asientos} == set("ABCDE")


def test_sembrar_otra_vez_no_cambia_nada(base):
    SembrarEventoDemo(base, OWNER, Reloj()).ejecutar()
    antes = copy.deepcopy(base.datos)
    assert SembrarEventoDemo(base, OWNER, Reloj(AHORA + timedelta(days=5))).ejecutar() is False
    assert base.datos == antes
