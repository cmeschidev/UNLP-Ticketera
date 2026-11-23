"""Repositorios SQL contra PostgreSQL real: unicidad por evento, toma concurrente de pendientes e
idempotencia del envío directo con pedidos simultáneos."""

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from fakes import CanalFake, DirectorioFake, RelojFijo

from notifications.application import casos as uc
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.puertos import EventoDuplicado, FiltroEnvios
from notifications.infrastructure.sql import SqlUnitOfWork

pytestmark = pytest.mark.integration

AHORA = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def evento(event_id: str, creada: datetime = AHORA, user_id: str = "u-1") -> Notificacion:
    return Notificacion.por_evento(
        user_id=user_id,
        plantilla="cortesia-emitida",
        parametros={"evento_nombre": "X", "inicio_evento": "Y", "link_registro": "http://l"},
        stream="sales.cortesia",
        event_id=event_id,
        event_type="sales.cortesia.emitida",
        ahora=creada,
    )


def test_guardar_y_leer(db):
    n = evento("e-1")
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(n)
    with SqlUnitOfWork(db) as uow:
        leida = uow.notificaciones.por_id(n.id)
        leida.marcar_enviada(AHORA)
        uow.notificaciones.guardar(leida)
    with SqlUnitOfWork(db) as uow:
        final = uow.notificaciones.por_id(n.id)
    assert final.estado is EstadoNotificacion.ENVIADA and final.parametros == n.parametros
    assert final.creada_en == AHORA and final.intentos == 1


def test_evento_duplicado_se_rechaza_y_no_deja_nada_a_medias(db):
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1"))
    with pytest.raises(EventoDuplicado), SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1"))
    with SqlUnitOfWork(db) as uow:
        items, _ = uow.notificaciones.listar(FiltroEnvios())
    assert len(items) == 1


def test_directas_con_event_id_nulo_no_chocan(db):
    with SqlUnitOfWork(db) as uow:
        for _ in range(2):
            uow.notificaciones.agregar(
                Notificacion.directa(
                    user_id="u", plantilla="completar-registro", parametros={}, cliente="identity", ahora=AHORA
                )
            )
    with SqlUnitOfWork(db) as uow:
        assert len(uow.notificaciones.listar(FiltroEnvios())[0]) == 2


def test_tomas_concurrentes_no_se_pisan(db):
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1"))
        uow.notificaciones.agregar(evento("e-2", AHORA + timedelta(seconds=1)))
    tomadas: list[str | None] = []
    barrera = threading.Barrier(2)

    def tomar():
        with SqlUnitOfWork(db) as uow:
            n = uow.notificaciones.tomar_pendiente(AHORA + timedelta(minutes=1))
            tomadas.append(n.event_id if n else None)
            barrera.wait(timeout=5)  # las dos transacciones abiertas a la vez

    hilos = [threading.Thread(target=tomar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)
    assert sorted(tomadas) == ["e-1", "e-2"]


def test_pendiente_futura_no_se_toma(db):
    n = evento("e-1")
    n.registrar_falla_transitoria("x", AHORA, base_segundos=60, max_intentos=6)
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(n)
    with SqlUnitOfWork(db) as uow:
        assert uow.notificaciones.tomar_pendiente(AHORA + timedelta(seconds=30)) is None
        assert uow.notificaciones.tomar_pendiente(AHORA + timedelta(seconds=61)).id == n.id


def test_listado_con_filtros_y_cursor(db):
    with SqlUnitOfWork(db) as uow:
        for i in range(5):
            uow.notificaciones.agregar(evento(f"e-{i}", AHORA + timedelta(seconds=i), user_id=f"u-{i % 2}"))
    with SqlUnitOfWork(db) as uow:
        pagina, cursor = uow.notificaciones.listar(FiltroEnvios(limite=2))
        assert [n.event_id for n in pagina] == ["e-4", "e-3"] and cursor == pagina[-1].id
        pagina2, cursor2 = uow.notificaciones.listar(FiltroEnvios(limite=2, desde=cursor))
        assert [n.event_id for n in pagina2] == ["e-2", "e-1"]
        resto, fin = uow.notificaciones.listar(FiltroEnvios(limite=2, desde=cursor2))
        assert [n.event_id for n in resto] == ["e-0"] and fin is None
        solo_u1, _ = uow.notificaciones.listar(FiltroEnvios(user_id="u-1"))
        assert {n.event_id for n in solo_u1} == {"e-1", "e-3"}
        assert uow.notificaciones.listar(FiltroEnvios(estado=EstadoNotificacion.FALLIDA))[0] == []


class CanalLento(CanalFake):
    def enviar(self, destinatario, mail):
        time.sleep(0.5)
        super().enviar(destinatario, mail)


def test_envios_directos_simultaneos_con_la_misma_clave(db):
    deps = uc.Dependencias(
        uow=lambda: SqlUnitOfWork(db),
        canal=CanalLento(),
        directorio=DirectorioFake(),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
    )
    respuestas: list[dict] = []

    def pedir():
        respuestas.append(
            uc.EnviarDirecto(deps)(
                cliente="identity",
                clave="k-1",
                plantilla_nombre="completar-registro",
                user_id="u-1",
                email="p@x.com",
                parametros={"link": "http://l/t/abc"},
            )
        )

    hilos = [threading.Thread(target=pedir) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)
    assert len(deps.canal.enviados) == 1
    assert len(respuestas) == 2 and respuestas[0]["envio_id"] == respuestas[1]["envio_id"]
    with SqlUnitOfWork(db) as uow:
        [n] = uow.notificaciones.listar(FiltroEnvios())[0]
    assert n.parametros == {"link": "[redactado]"}
