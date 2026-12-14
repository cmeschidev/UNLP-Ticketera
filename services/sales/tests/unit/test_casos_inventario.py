"""Casos de uso del inventario con fakes de catalog y del repositorio (sin base ni red)."""

import copy
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta

import pytest
from fabricas import AHORA, CacheFalsa, config, reprogramar

from sales.application.inventario import (
    ConsultarDisponibilidad,
    SincronizarCatalogo,
    SincronizarInventario,
    SuspenderEvento,
)
from sales.domain.errores import (
    CatalogoNoDisponible,
    CatalogoRechazo,
    ConfiguracionInmutable,
    ConfiguracionInvalida,
    EventoNoEncontrado,
)
from sales.domain.inventario import InventarioDeEvento, Resultado
from sales.domain.listado import ParametrosProvisorios
from sales.domain.puertos import ListadoDeCatalog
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
            descriptivos=config.descriptivos if config.descriptivos is not None else actual.descriptivos,
        )

    def eventos_habilitados(self):
        return [e for e, inv in self.datos.items() if inv.estado is EstadoVenta.HABILITADO]

    def suspender(self, evento_id, ahora):
        actual = self.datos.get(evento_id)
        if actual is None or actual.estado is not EstadoVenta.HABILITADO:
            return False
        self.datos[evento_id] = replace(actual, estado=EstadoVenta.SUSPENDIDO)
        return True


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


def test_lugar_cambiado_actualiza_sin_tocar_el_inventario(base):
    from sales.domain.configuracion import DatosDescriptivos

    sincronizar(base, replace(config(), descriptivos=DatosDescriptivos("Teatro Argentino")))
    sectores = base.datos["101"].sectores
    r = sincronizar(base, replace(config(), descriptivos=DatosDescriptivos("Sala Ópera", None, "eventos/e.webp")))
    assert r.resultado is Resultado.ACTUALIZADO
    assert base.datos["101"].descriptivos == DatosDescriptivos("Sala Ópera", None, "eventos/e.webp")
    assert base.datos["101"].sectores == sectores


def test_catalog_sin_descriptivos_los_conserva(base):
    from sales.domain.configuracion import DatosDescriptivos

    sincronizar(base, replace(config(), descriptivos=DatosDescriptivos("Teatro Argentino")))
    assert sincronizar(base, config()).resultado is Resultado.SIN_CAMBIOS
    assert base.datos["101"].descriptivos.lugar == "Teatro Argentino"


def test_ruta_descartada_se_registra(base):
    from structlog.testing import capture_logs

    from sales.domain.configuracion import DatosDescriptivos

    descriptivos = DatosDescriptivos.desde_catalog("Teatro", "https://otro.sitio/x.png", None)
    with capture_logs() as logs:
        r = sincronizar(base, replace(config(), descriptivos=descriptivos))
    assert r.resultado is Resultado.CREADO
    aviso = [entrada for entrada in logs if entrada["event"] == "imagen_de_catalog_descartada"]
    assert aviso == [
        {"event": "imagen_de_catalog_descartada", "evento_id": "101", "campos": ["imagen_hero"], "log_level": "warning"}
    ]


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


def test_evento_cancelado_no_se_reactiva(base):
    sincronizar(base, replace(config(), estado=EstadoVenta.CANCELADO))
    r = sincronizar(base, config())  # catalog lo sigue informando publicado
    assert r.resultado is Resultado.SIN_CAMBIOS and base.datos["101"].estado is EstadoVenta.CANCELADO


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
    return ConsultarDisponibilidad(base, reloj=Reloj(momento)).ejecutar(evento_id)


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


# --- ConsultarDisponibilidad con la copia (etapa2-sales-cache-disponibilidad) -----------------


class BaseQueCuenta(Base):
    def __init__(self):
        super().__init__()
        self.lecturas = 0

    @contextmanager
    def __call__(self):
        self.lecturas += 1
        with super().__call__() as repo:
            yield repo


def test_acierto_no_lee_la_base():
    base, cache = BaseQueCuenta(), CacheFalsa()
    cache.copias["101"] = InventarioDeEvento.desde_configuracion(config())
    d = ConsultarDisponibilidad(base, cache, Reloj()).ejecutar("101")
    assert d.inventario == cache.copias["101"] and d.a_la_venta is True
    assert base.lecturas == 0 and cache.escrituras == []


def test_fallo_lee_la_base_y_escribe_la_copia():
    base, cache = BaseQueCuenta(), CacheFalsa()
    sincronizar(base, config())
    base.lecturas = 0
    d = ConsultarDisponibilidad(base, cache, Reloj()).ejecutar("101")
    assert base.lecturas == 1 and cache.escrituras == ["101"]
    assert cache.copias["101"] == d.inventario == base.datos["101"]


def test_evento_inexistente_no_escribe_la_copia(base):
    cache = CacheFalsa()
    with pytest.raises(EventoNoEncontrado):
        ConsultarDisponibilidad(base, cache, Reloj()).ejecutar("999")
    assert cache.escrituras == []


def test_cache_caida_responde_desde_la_base(base):
    sincronizar(base, config())
    d = ConsultarDisponibilidad(base, CacheFalsa(caida=True), Reloj()).ejecutar("101")
    assert d.inventario == base.datos["101"]


@pytest.mark.parametrize(
    ("momento", "a_la_venta"),
    [
        (AHORA - timedelta(days=2), False),  # antes de la apertura
        (AHORA, True),
        (config().ventas.hasta, False),  # cierre exclusivo
    ],
)
def test_a_la_venta_con_la_hora_actual_sobre_la_misma_copia(momento, a_la_venta):
    cache = CacheFalsa()
    cache.copias["101"] = InventarioDeEvento.desde_configuracion(config())
    assert ConsultarDisponibilidad(BaseQueCuenta(), cache, Reloj(momento)).ejecutar("101").a_la_venta is a_la_venta


# --- RefrescarDisponibilidad desde la sincronización y la suspensión ------------------------


def test_sincronizar_refresca_al_crear_y_al_actualizar(base):
    cache = CacheFalsa()
    SincronizarInventario(base, Reloj(), cache).ejecutar("101", Catalogo(config()))
    assert cache.escrituras == ["101"] and cache.copias["101"] == base.datos["101"]

    SincronizarInventario(base, Reloj(), cache).ejecutar("101", Catalogo(replace(config(), nombre="Otro")))
    assert cache.escrituras == ["101", "101"] and cache.copias["101"].nombre == "Otro"


def test_sincronizar_sin_cambios_no_refresca(base):
    sincronizar(base, config())
    cache = CacheFalsa()
    r = SincronizarInventario(base, Reloj(), cache).ejecutar("101", Catalogo(config()))
    assert r.resultado is Resultado.SIN_CAMBIOS and cache.escrituras == []


def test_sincronizar_rechazado_no_refresca(base):
    cache = CacheFalsa()
    with pytest.raises(CatalogoNoDisponible):
        SincronizarInventario(base, Reloj(), cache).ejecutar("101", Catalogo(CatalogoNoDisponible("caído")))
    assert cache.escrituras == []


def test_suspender_refresca_solo_si_suspendio(base):
    sincronizar(base, config())
    cache = CacheFalsa()
    assert SuspenderEvento(base, Reloj(), cache).ejecutar("101") is True
    assert cache.escrituras == ["101"] and cache.copias["101"].estado is EstadoVenta.SUSPENDIDO

    assert SuspenderEvento(base, Reloj(), cache).ejecutar("101") is False
    assert cache.escrituras == ["101"]


def test_ciclo_pasa_la_cache_y_no_refresca_salteados_ni_sin_cambios(base):
    cache = CacheFalsa()
    SincronizarCatalogo(base, Listado(evento("e-1"), evento("e-2")), PROVISORIOS, Reloj(), cache).ciclo()
    assert sorted(cache.escrituras) == ["e-1", "e-2"]

    cache.escrituras.clear()
    invalido = {**evento("e-3"), "sectores": "roto"}
    cambio_comercial = evento("e-2", precio_campo="99.00")
    r = SincronizarCatalogo(
        base, Listado(evento("e-1"), cambio_comercial, invalido), PROVISORIOS, Reloj(), cache
    ).ciclo()
    assert (r.sin_cambios, r.salteados) == (1, 2)
    assert cache.escrituras == []


def test_ciclo_refresca_los_suspendidos(base):
    cache = CacheFalsa()
    SincronizarCatalogo(base, Listado(evento("e-1"), evento("e-2")), PROVISORIOS, Reloj(), cache).ciclo()
    cache.escrituras.clear()
    r = SincronizarCatalogo(base, Listado(evento("e-1")), PROVISORIOS, Reloj(), cache).ciclo()
    assert r.suspendidos == 1 and cache.escrituras == ["e-2"]
    assert cache.copias["e-2"].estado is EstadoVenta.SUSPENDIDO


# --- SincronizarCatalogo (ciclo periódico desde el listado) -----------------------------------

PROVISORIOS = ParametrosProvisorios(duracion=timedelta(hours=3), owner_id="owner-provisorio")


def evento(eid="e-1", *, precio_campo="50.00", inicio_venta="2026-11-01T00:00:00Z") -> dict:
    return {
        "id": eid,
        "nombre": f"Evento {eid}",
        "fecha_inicio": "2026-12-15",
        "hora_inicio": "20:00:00",
        "inicio_venta": inicio_venta,
        "sectores": [
            {"id": f"{eid}-p", "nombre": "Platea", "es_numerado": True, "capacidad": 12, "precio": "100.00"},
            {"id": f"{eid}-c", "nombre": "Campo", "es_numerado": False, "capacidad": 50, "precio": precio_campo},
        ],
    }


class Listado:
    def __init__(self, *eventos, completo=True, error=None):
        self.eventos, self.completo, self.error = list(eventos), completo, error

    def listar(self):
        if self.error:
            raise self.error
        return ListadoDeCatalog(tuple(self.eventos), self.completo)


def ciclo(base, listado):
    return SincronizarCatalogo(base, listado, PROVISORIOS, Reloj()).ciclo()


def test_primer_ciclo_crea_los_eventos(base):
    r = ciclo(base, Listado(evento("e-1"), evento("e-2"), evento("e-3")))
    assert (r.creados, r.salteados, r.suspendidos) == (3, 0, 0)
    assert {e: inv.estado for e, inv in base.datos.items()} == {
        "e-1": EstadoVenta.HABILITADO,
        "e-2": EstadoVenta.HABILITADO,
        "e-3": EstadoVenta.HABILITADO,
    }
    platea, campo = base.datos["e-1"].sectores
    assert (len(platea.asientos), campo.capacidad, base.datos["e-1"].owner_id) == (12, 50, "owner-provisorio")


def test_ciclo_repetido_sin_cambios(base):
    ciclo(base, Listado(evento("e-1"), evento("e-2")))
    antes = copy.deepcopy(base.datos)
    r = ciclo(base, Listado(evento("e-1"), evento("e-2")))
    assert (r.sin_cambios, r.cambios) == (2, 0)
    assert base.datos == antes


def test_owner_real_reemplaza_al_provisorio(base):
    """Un evento sincronizado antes de que catalog expusiera `owner_id` pasa al organizador real."""
    ciclo(base, Listado(evento("e-1")))
    assert base.datos["e-1"].owner_id == "owner-provisorio"

    r = ciclo(base, Listado({**evento("e-1"), "owner_id": "00000000-0000-4000-8000-000000000101", "moneda": "ARS"}))

    assert (r.cambios, r.salteados) == (1, 0)
    assert base.datos["e-1"].owner_id == "00000000-0000-4000-8000-000000000101"


def test_evento_en_otra_moneda_se_saltea(base):
    r = ciclo(base, Listado({**evento("e-1"), "moneda": "USD"}, evento("e-2")))
    assert (r.creados, r.salteados) == (1, 1)
    assert set(base.datos) == {"e-2"}


def test_evento_invalido_no_frena_a_los_demas(base):
    r = ciclo(base, Listado(evento("e-1", inicio_venta="2027-01-01T00:00:00Z"), evento("e-2"), {"id": "e-3"}))
    assert (r.creados, r.salteados) == (1, 2)
    assert set(base.datos) == {"e-2"}


def test_cambio_comercial_queda_como_estaba(base):
    ciclo(base, Listado(evento("e-1"), evento("e-2")))
    r = ciclo(base, Listado(evento("e-1", precio_campo="60.00"), evento("e-2")))
    assert (r.salteados, r.sin_cambios) == (1, 1)
    assert str(base.datos["e-1"].sectores[1].precio) == "50.00"


def test_evento_despublicado_se_suspende_y_vuelve(base):
    ciclo(base, Listado(evento("e-1"), evento("e-2")))
    r = ciclo(base, Listado(evento("e-1")))
    assert r.suspendidos == 1 and base.datos["e-2"].estado is EstadoVenta.SUSPENDIDO
    assert len(base.datos["e-2"].sectores) == 2  # no se borra nada
    r = ciclo(base, Listado(evento("e-1"), evento("e-2")))
    assert r.actualizados == 1 and base.datos["e-2"].estado is EstadoVenta.HABILITADO


def test_evento_cancelado_queda_cancelado(base):
    ciclo(base, Listado(evento("e-1")))
    base.datos["e-1"] = replace(base.datos["e-1"], estado=EstadoVenta.CANCELADO)
    ciclo(base, Listado(evento("e-1")))
    assert base.datos["e-1"].estado is EstadoVenta.CANCELADO
    ciclo(base, Listado())
    assert base.datos["e-1"].estado is EstadoVenta.CANCELADO


def test_evento_que_no_esta_en_catalog_se_suspende(base):
    """El evento demo de una base anterior no está en el listado: queda SUSPENDIDO."""
    sincronizar(base, config(900001))
    ciclo(base, Listado(evento("e-1")))
    assert base.datos["900001"].estado is EstadoVenta.SUSPENDIDO


def test_listado_incompleto_no_suspende(base):
    ciclo(base, Listado(evento("e-1"), evento("e-2")))
    r = ciclo(base, Listado(evento("e-1"), completo=False))
    assert r.suspendidos == 0 and base.datos["e-2"].estado is EstadoVenta.HABILITADO


def test_evento_publicado_pero_invalido_no_se_suspende(base):
    ciclo(base, Listado(evento("e-1"), evento("e-2")))
    ciclo(base, Listado(evento("e-1"), {"id": "e-2", "nombre": "sin fechas"}))
    assert base.datos["e-2"].estado is EstadoVenta.HABILITADO


def test_catalog_caido_no_cambia_nada(base):
    ciclo(base, Listado(evento("e-1")))
    antes = copy.deepcopy(base.datos)
    with pytest.raises(CatalogoNoDisponible):
        ciclo(base, Listado(error=CatalogoNoDisponible("catalog caído")))
    assert base.datos == antes


def test_ejecutar_devuelve_la_cantidad_de_cambios(base):
    caso = SincronizarCatalogo(base, Listado(evento("e-1"), evento("e-2")), PROVISORIOS, Reloj())
    assert caso.ejecutar() == 2
    assert caso.ejecutar() == 0
