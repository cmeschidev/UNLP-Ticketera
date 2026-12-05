import json

import pytest
from fakes import CanalFake, DatosEnMemoria, DirectorioFake, RelojFijo

from notifications.application import casos as uc
from notifications.application.errores import Conflicto, DatosInvalidos, EnvioNoDisponible, NoEncontrado
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import EstadoNotificacion, Origen
from notifications.domain.plantillas import REDACTADO
from notifications.domain.puertos import FallaDefinitiva, FallaTransitoria, FiltroEnvios

DATA = {
    "entrada_id": "en-1",
    "evento_id": "ev-1",
    "evento_nombre": "Recital X",
    "inicio_evento": "2026-12-01T21:00:00-03:00",
    "user_id": "u-1",
    "owner_id": "u-owner",
}


def campos(event_id="e-1", **cambios):
    base = {
        "event_id": event_id,
        "event_type": "sales.cortesia.emitida",
        "version": "1",
        "occurred_at": "2026-11-22T12:00:00+00:00",
        "request_id": "",
        "data": json.dumps(DATA),
    }
    return {**base, **cambios}


@pytest.fixture
def entorno():
    datos = DatosEnMemoria()
    deps = uc.Dependencias(
        uow=datos.uow,
        canal=CanalFake(),
        directorio=DirectorioFake({"u-1": "invitado@x.com"}),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        backoff_segundos=30,
        max_intentos=3,
        lote_entrega=10,
    )
    return datos, deps


# --- RegistrarNotificacionDeEvento ----------------------------------------------------------------


def test_evento_con_regla_registra_pendiente(entorno):
    datos, deps = entorno
    r = uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    assert r.resultado is uc.ResultadoEvento.REGISTRADA
    [n] = datos.notificaciones.values()
    assert (n.estado, n.origen, n.event_id, n.stream, n.user_id) == (
        EstadoNotificacion.PENDIENTE,
        Origen.EVENTO,
        "e-1",
        "sales.cortesia",
        "u-1",
    )


def test_evento_duplicado_no_crea_otra(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    registrar("sales.cortesia", campos())
    assert registrar("sales.cortesia", campos()).resultado is uc.ResultadoEvento.DUPLICADO
    assert len(datos.notificaciones) == 1


def test_evento_sin_regla_e_invalido(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    assert registrar("x", campos(event_type="otro.evento")).resultado is uc.ResultadoEvento.SIN_REGLA
    r = registrar("sales.cortesia", campos(version="2"))
    assert r.resultado is uc.ResultadoEvento.VERSION_NO_SOPORTADA and "versión 2" in r.motivo
    r = registrar("sales.cortesia", campos(data=json.dumps({**DATA, "user_id": ""})))
    assert r.resultado is uc.ResultadoEvento.INVALIDO and "user_id" in r.motivo
    assert datos.notificaciones == {}


# --- EntregarPendientes ---------------------------------------------------------------------------


def test_entrega_exitosa(entorno):
    datos, deps = entorno
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    assert uc.EntregarPendientes(deps)() == 1
    [enviado] = deps.canal.enviados
    assert enviado.destinatario == "invitado@x.com" and "Recital X" in enviado.mail.asunto
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.ENVIADA and n.intentos == 1
    assert uc.EntregarPendientes(deps)() == 0  # no queda nada pendiente


def test_falla_transitoria_reintenta_con_backoff_y_termina_fallida(entorno):
    datos, deps = entorno
    deps.canal.siempre_falla = FallaTransitoria("smtp caído")
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    entregar = uc.EntregarPendientes(deps)
    assert entregar() == 1
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.PENDIENTE and n.intentos == 1 and n.ultimo_error == "smtp caído"
    assert entregar() == 0  # todavía no pasó el backoff
    deps.reloj.avanzar(30)
    entregar()
    deps.reloj.avanzar(60)
    entregar()
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.FALLIDA and n.intentos == 3


def test_vuelve_el_servidor_antes_de_agotar(entorno):
    datos, deps = entorno
    deps.canal.fallas = [FallaTransitoria("timeout")]
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    entregar = uc.EntregarPendientes(deps)
    entregar()
    deps.reloj.avanzar(30)
    entregar()
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.ENVIADA and n.intentos == 2


def test_destinatario_inexistente_falla_sin_reintentos(entorno):
    datos, deps = entorno
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos(data=json.dumps({**DATA, "user_id": "u-nadie"})))
    uc.EntregarPendientes(deps)()
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.FALLIDA and n.ultimo_error == "destinatario_inexistente"


def test_identity_caido_queda_pendiente(entorno):
    datos, deps = entorno
    deps.directorio.caido = True
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    uc.EntregarPendientes(deps)()
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.PENDIENTE and "identity" in n.ultimo_error


def test_una_falla_no_frena_al_resto(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    registrar("sales.cortesia", campos("e-mala", data=json.dumps({**DATA, "user_id": "u-nadie"})))
    deps.reloj.avanzar(1)
    registrar("sales.cortesia", campos("e-buena"))
    assert uc.EntregarPendientes(deps)() == 2
    estados = {n.event_id: n.estado for n in datos.notificaciones.values()}
    assert estados == {"e-mala": EstadoNotificacion.FALLIDA, "e-buena": EstadoNotificacion.ENVIADA}
    assert [e.destinatario for e in deps.canal.enviados] == ["invitado@x.com"]


# --- EnviarDirecto --------------------------------------------------------------------------------


def enviar(deps, clave="k-1", **cambios):
    pedido = {
        "cliente": "identity",
        "clave": clave,
        "plantilla_nombre": "completar-registro",
        "user_id": "u-1",
        "email": "persona@x.com",
        "parametros": {"link": "http://localhost:3001/completar-registro/token-secreto"},
    }
    return uc.EnviarDirecto(deps)(**{**pedido, **cambios})


def test_envio_directo_envia_y_redacta_el_link(entorno):
    datos, deps = entorno
    r = enviar(deps)
    assert r["estado"] == "enviada" and r["user_id"] == "u-1"
    [enviado] = deps.canal.enviados
    assert enviado.destinatario == "persona@x.com" and "token-secreto" in enviado.mail.texto
    n = datos.notificaciones[r["envio_id"]]
    assert n.origen is Origen.DIRECTO and n.cliente == "identity" and n.parametros == {"link": REDACTADO}
    assert "token-secreto" not in repr(n)


def test_envio_directo_idempotente(entorno):
    datos, deps = entorno
    primera = enviar(deps)
    assert enviar(deps) == primera
    assert len(deps.canal.enviados) == 1 and len(datos.notificaciones) == 1


def test_misma_clave_otro_cuerpo_es_conflicto(entorno):
    _, deps = entorno
    enviar(deps)
    with pytest.raises(Conflicto):
        enviar(deps, email="otra@x.com")


def test_plantilla_invalida_para_envio_directo(entorno):
    datos, deps = entorno
    with pytest.raises(DatosInvalidos, match="no admite envío directo"):
        enviar(deps, plantilla_nombre="cortesia-emitida")
    with pytest.raises(DatosInvalidos, match="link"):
        enviar(deps, parametros={})
    assert datos.notificaciones == {} and deps.canal.enviados == []


@pytest.mark.parametrize("falla", [FallaTransitoria("smtp caído"), FallaDefinitiva("rechazado")])
def test_envio_directo_fallido_es_503_y_queda_registrado(entorno, falla):
    datos, deps = entorno
    deps.canal.fallas = [falla]
    with pytest.raises(EnvioNoDisponible):
        enviar(deps)
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.FALLIDA and n.parametros == {"link": REDACTADO}
    # con la misma clave se puede volver a intentar: el fallo no guardó respuesta
    assert enviar(deps)["estado"] == "enviada"


def test_notificacion_directa_no_la_toma_la_entrega(entorno):
    _, deps = entorno
    deps.canal.fallas = [FallaTransitoria("x")]
    with pytest.raises(EnvioNoDisponible):
        enviar(deps)
    assert uc.EntregarPendientes(deps)() == 0


# --- Consultas ------------------------------------------------------------------------------------


def test_consultar_y_ver(entorno):
    datos, deps = entorno
    r = enviar(deps)
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    items, _ = uc.ConsultarEnvios(deps)(FiltroEnvios(estado=EstadoNotificacion.ENVIADA))
    assert [n.id for n in items] == [r["envio_id"]]
    assert uc.VerEnvio(deps)(r["envio_id"]).plantilla == "completar-registro"
    with pytest.raises(NoEncontrado):
        uc.VerEnvio(deps)("no-existe")
