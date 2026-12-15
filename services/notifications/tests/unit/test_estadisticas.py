from datetime import timedelta

import pytest
from fakes import AvisoFake, CifradorFake, DatosEnMemoria, DirectorioFake, RelojFijo, canales_fake

from notifications.application import casos as uc
from notifications.application.estadisticas import ConsultarEstadisticas
from notifications.domain.canales import Canal
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import Notificacion
from notifications.domain.puertos import ConteoCanal


@pytest.fixture
def entorno():
    datos = DatosEnMemoria()
    reloj = RelojFijo()
    deps = uc.Dependencias(
        uow=datos.uow,
        canales=canales_fake(),
        directorio=DirectorioFake({}),
        reloj=reloj,
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        cifrador=CifradorFake(),
        aviso=AvisoFake(),
    )
    return datos, deps, reloj.ahora()


def envio(datos, ahora, *, canal=Canal.EMAIL, hace=timedelta(minutes=1), estado="pendiente"):
    destino = "a@x.com" if canal is Canal.EMAIL else "+5492215550101"
    n = Notificacion.directa(
        plantilla="p", parametros={}, cliente="sales", canal=canal, destino=destino, ahora=ahora - hace
    )
    if estado == "enviada":
        n.marcar_enviada(ahora)
    elif estado == "fallida":
        n.registrar_falla_definitiva("rechazado")
    datos.notificaciones[n.id] = n


def test_escenario_de_la_spec(entorno):
    datos, deps, ahora = entorno
    for minutos in (12, 5, 1):
        envio(datos, ahora, hace=timedelta(minutes=minutos))
    envio(datos, ahora, canal=Canal.SMS)
    for _ in range(5):
        envio(datos, ahora, hace=timedelta(hours=3), estado="enviada")
    for _ in range(2):
        envio(datos, ahora, hace=timedelta(hours=1), estado="fallida")
    envio(datos, ahora, hace=timedelta(days=2), estado="fallida")

    v = ConsultarEstadisticas(deps)()

    assert (v.pendientes, v.pendiente_mas_antiguo_min, v.enviadas, v.fallidas) == (4, 12, 5, 2)
    assert v.por_canal == ((Canal.EMAIL, ConteoCanal(3, 5, 2)), (Canal.SMS, ConteoCanal(1, 0, 0)))


def test_cola_vacia(entorno):
    _, deps, _ = entorno
    v = ConsultarEstadisticas(deps)()
    assert (v.pendientes, v.enviadas, v.fallidas, v.pendiente_mas_antiguo_min) == (0, 0, 0, None)
    assert v.por_canal == ((Canal.EMAIL, ConteoCanal()), (Canal.SMS, ConteoCanal()))


def test_no_modifica_la_cola(entorno):
    datos, deps, ahora = entorno
    envio(datos, ahora)
    antes = {k: (n.estado, n.intentos) for k, n in datos.notificaciones.items()}
    ConsultarEstadisticas(deps)()
    assert {k: (n.estado, n.intentos) for k, n in datos.notificaciones.items()} == antes
