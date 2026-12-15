"""Repositorios SQL contra PostgreSQL real: unicidad por evento, toma concurrente de pendientes,
idempotencia del envío directo con pedidos simultáneos y plantillas con control de versión."""

import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import AvisoFake, DirectorioFake, RelojFijo, canales_fake

from notifications.application import casos as uc
from notifications.domain.canales import Canal
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import EstadoNotificacion, Notificacion
from notifications.domain.plantillas import COMPLETAR_REGISTRO, PLANTILLAS_SISTEMA, Plantilla, Variable, VarianteSms
from notifications.domain.puertos import (
    ConteoCanal,
    EventoDuplicado,
    FiltroEnvios,
    FiltroPlantillas,
    PlantillaDuplicada,
    VersionDesactualizada,
)
from notifications.infrastructure.cifrado import CifradorFernet
from notifications.infrastructure.sql import SqlUnitOfWork
from notifications.settings import CLAVE_CIFRADO_DESARROLLO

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


def test_un_evento_con_varios_destinatarios(db):
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1", user_id="u-admin-1"))
        uow.notificaciones.agregar(evento("e-1", user_id="u-admin-2"))
    with pytest.raises(EventoDuplicado), SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1", user_id="u-admin-3"))
        uow.notificaciones.agregar(evento("e-1", user_id="u-admin-1"))  # repetido: se deshace todo
    with SqlUnitOfWork(db) as uow:
        items, _ = uow.notificaciones.listar(FiltroEnvios())
    assert sorted(n.user_id for n in items) == ["u-admin-1", "u-admin-2"]


def directa(canal=Canal.SMS, destino="+5492215550101", **kw) -> Notificacion:
    return Notificacion.directa(
        plantilla="completar-registro",
        parametros={"link": "[redactado]"},
        cliente="identity",
        canal=canal,
        destino=destino,
        ahora=AHORA,
        **kw,
    )


def test_directas_con_event_id_nulo_no_chocan(db):
    with SqlUnitOfWork(db) as uow:
        for _ in range(2):
            uow.notificaciones.agregar(directa())
    with SqlUnitOfWork(db) as uow:
        assert len(uow.notificaciones.listar(FiltroEnvios())[0]) == 2


def test_campos_de_canal_destino_version_y_secretos(db):
    n = directa(secretos_cifrados=b"\x00cifrado\xff")
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(n)
    with SqlUnitOfWork(db) as uow:
        leida = uow.notificaciones.por_id(n.id)
        assert (leida.canal, leida.destino, leida.user_id) == (Canal.SMS, "+5492215550101", None)
        assert leida.secretos_cifrados == b"\x00cifrado\xff"
        leida.marcar_enviada(AHORA, plantilla_version=3)
        uow.notificaciones.guardar(leida)
    with SqlUnitOfWork(db) as uow:
        final = uow.notificaciones.por_id(n.id)
    assert final.secretos_cifrados is None and final.plantilla_version == 3


def test_filtro_por_canal(db):
    with SqlUnitOfWork(db) as uow:
        uow.notificaciones.agregar(evento("e-1"))
        uow.notificaciones.agregar(directa())
    with SqlUnitOfWork(db) as uow:
        [sms] = uow.notificaciones.listar(FiltroEnvios(canal=Canal.SMS))[0]
        [mail] = uow.notificaciones.listar(FiltroEnvios(canal=Canal.EMAIL))[0]
    assert sms.destino == "+5492215550101" and mail.event_id == "e-1"


def con_estado(n: Notificacion, estado: EstadoNotificacion) -> Notificacion:
    if estado is EstadoNotificacion.ENVIADA:
        n.marcar_enviada(n.creada_en)
    elif estado is EstadoNotificacion.FALLIDA:
        n.registrar_falla_definitiva("rechazado")
    return n


def test_conteos_por_canal(db):
    hace = lambda **kw: AHORA - timedelta(**kw)  # noqa: E731
    with SqlUnitOfWork(db) as uow:
        for i, creada in enumerate((hace(days=3), hace(minutes=5), hace(minutes=1))):
            uow.notificaciones.agregar(evento(f"p-{i}", creada))  # pendientes por email, uno viejo
        for i in range(2):
            uow.notificaciones.agregar(con_estado(evento(f"e-{i}", hace(hours=2)), EstadoNotificacion.ENVIADA))
        uow.notificaciones.agregar(con_estado(evento("f-1", hace(hours=1)), EstadoNotificacion.FALLIDA))
        uow.notificaciones.agregar(con_estado(evento("f-viejo", hace(days=2)), EstadoNotificacion.FALLIDA))
        uow.notificaciones.agregar(con_estado(evento("e-viejo", hace(days=2)), EstadoNotificacion.ENVIADA))
        uow.notificaciones.agregar(con_estado(directa(), EstadoNotificacion.ENVIADA))
    with SqlUnitOfWork(db) as uow:
        conteos = uow.notificaciones.contar_por_canal(hace(hours=24))
        antiguo = uow.notificaciones.pendiente_mas_antiguo()
    assert conteos == {Canal.EMAIL: ConteoCanal(3, 2, 1), Canal.SMS: ConteoCanal(0, 1, 0)}
    assert antiguo == hace(days=3)


def test_conteos_sin_envios(db):
    with SqlUnitOfWork(db) as uow:
        assert uow.notificaciones.contar_por_canal(AHORA - timedelta(hours=24)) == {}
        assert uow.notificaciones.pendiente_mas_antiguo() is None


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


class AvisoLento(AvisoFake):
    def avisar(self, envio_id):
        time.sleep(0.3)
        super().avisar(envio_id)


def test_envios_directos_simultaneos_con_la_misma_clave(db):
    deps = uc.Dependencias(
        uow=lambda: SqlUnitOfWork(db),
        canales=canales_fake(),
        directorio=DirectorioFake(),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        cifrador=CifradorFernet([CLAVE_CIFRADO_DESARROLLO]),
        aviso=AvisoLento(),
    )
    respuestas: list[dict] = []

    def pedir():
        respuestas.append(
            uc.EncolarEnvioDirecto(deps)(
                cliente="identity",
                clave="k-1",
                plantilla_nombre="completar-registro",
                canal=Canal.EMAIL,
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
    assert len(respuestas) == 2 and respuestas[0]["envio_id"] == respuestas[1]["envio_id"]
    with SqlUnitOfWork(db) as uow:
        [n] = uow.notificaciones.listar(FiltroEnvios())[0]
    assert n.parametros == {"link": "[redactado]"} and deps.cifrador.descifrar(n.secretos_cifrados) == {
        "link": "http://l/t/abc"
    }


# --- plantillas ---


NUEVA = Plantilla(
    nombre="recordatorio",
    descripcion="Recordatorio",
    variables=(Variable("evento"),),
    sms=VarianteSms("Mañana es {{ evento }}"),
    actualizada_en=AHORA,
    actualizada_por="admin-1",
    creada_en=AHORA,
)


def test_plantillas_del_sistema_sembradas(db):
    with SqlUnitOfWork(db) as uow:
        guardadas = uow.plantillas.listar(FiltroPlantillas())
    assert [p.nombre for p in guardadas] == sorted(p.nombre for p in PLANTILLAS_SISTEMA)
    for p in guardadas:
        esperada = next(x for x in PLANTILLAS_SISTEMA if x.nombre == p.nombre)
        assert (p.variables, p.email, p.sms, p.sistema, p.version) == (
            esperada.variables,
            esperada.email,
            esperada.sms,
            True,
            1,
        )


def test_alta_lectura_y_filtros(db):
    with SqlUnitOfWork(db) as uow:
        uow.plantillas.agregar(NUEVA)
    with SqlUnitOfWork(db) as uow:
        leida = uow.plantillas.por_nombre("recordatorio")
        solo_sms = [p.nombre for p in uow.plantillas.listar(FiltroPlantillas(canal=Canal.SMS))]
        inactivas = uow.plantillas.listar(FiltroPlantillas(activa=False))
    assert leida == NUEVA and leida.creada_en == AHORA
    assert solo_sms == ["completar-registro", "compra-confirmada", "recordatorio"] and inactivas == []
    with SqlUnitOfWork(db) as uow:
        assert uow.plantillas.por_nombre("no-existe") is None


def test_alta_duplicada(db):
    with SqlUnitOfWork(db) as uow:
        uow.plantillas.agregar(NUEVA)
    with pytest.raises(PlantillaDuplicada), SqlUnitOfWork(db) as uow:
        uow.plantillas.agregar(NUEVA)


def test_altas_simultaneas_una_sola_gana(db):
    resultados: list[str] = []
    barrera = threading.Barrier(2)

    def alta():
        try:
            with SqlUnitOfWork(db) as uow:
                barrera.wait(timeout=5)
                uow.plantillas.agregar(NUEVA)
            resultados.append("ok")
        except PlantillaDuplicada:
            resultados.append("duplicada")

    hilos = [threading.Thread(target=alta) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)
    assert sorted(resultados) == ["duplicada", "ok"]


def test_modificacion_optimista(db):
    with SqlUnitOfWork(db) as uow:
        p = uow.plantillas.por_nombre("completar-registro")
    v2 = replace(p, descripcion="cambio", version=2, actualizada_por="admin-2")
    with SqlUnitOfWork(db) as uow:
        uow.plantillas.actualizar(v2, 1)
    with pytest.raises(VersionDesactualizada), SqlUnitOfWork(db) as uow:
        uow.plantillas.actualizar(replace(p, descripcion="otro", version=2), 1)
    with SqlUnitOfWork(db) as uow:
        final = uow.plantillas.por_nombre("completar-registro")
    assert (final.descripcion, final.version, final.actualizada_por) == ("cambio", 2, "admin-2")
    assert final.sms == COMPLETAR_REGISTRO.sms


def test_modificaciones_simultaneas_una_sola_gana(db):
    with SqlUnitOfWork(db) as uow:
        p = uow.plantillas.por_nombre("completar-registro")
    resultados: list[str] = []
    barrera = threading.Barrier(2)

    def modificar(descripcion: str):
        barrera.wait(timeout=5)
        try:
            with SqlUnitOfWork(db) as uow:
                uow.plantillas.actualizar(replace(p, descripcion=descripcion, version=2), 1)
            resultados.append(descripcion)
        except VersionDesactualizada:
            resultados.append("conflicto")

    hilos = [threading.Thread(target=modificar, args=(d,)) for d in ("a", "b")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)
    assert resultados.count("conflicto") == 1
    with SqlUnitOfWork(db) as uow:
        assert uow.plantillas.por_nombre("completar-registro").descripcion in resultados
