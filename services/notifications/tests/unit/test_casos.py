import json
from dataclasses import replace

import pytest
from fakes import AvisoFake, CifradorFake, DatosEnMemoria, DirectorioFake, RelojFijo, canales_fake

from notifications.application import casos as uc
from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.domain.canales import Canal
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
LINK = "http://localhost:3001/completar-registro/token-secreto"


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
        canales=canales_fake(),
        directorio=DirectorioFake({"u-1": "invitado@x.com"}),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        cifrador=CifradorFake(),
        aviso=AvisoFake(),
        backoff_segundos=30,
        max_intentos=3,
        lote_entrega=10,
    )
    return datos, deps


def email(deps):
    return deps.canales[Canal.EMAIL]


def sms(deps):
    return deps.canales[Canal.SMS]


# --- RegistrarNotificacionDeEvento ----------------------------------------------------------------


def test_evento_con_regla_registra_pendiente_y_avisa(entorno):
    datos, deps = entorno
    r = uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    assert r.resultado is uc.ResultadoEvento.REGISTRADA
    [n] = datos.notificaciones.values()
    assert (n.estado, n.origen, n.event_id, n.stream, n.user_id, n.canal) == (
        EstadoNotificacion.PENDIENTE,
        Origen.EVENTO,
        "e-1",
        "sales.cortesia",
        "u-1",
        Canal.EMAIL,
    )
    assert n.destino is None and n.secretos_cifrados is None  # la cortesía no tiene secretos
    assert deps.aviso.avisos == [n.id]


def test_evento_duplicado_no_crea_otra(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    registrar("sales.cortesia", campos())
    assert registrar("sales.cortesia", campos()).resultado is uc.ResultadoEvento.DUPLICADO
    assert len(datos.notificaciones) == 1 and len(deps.aviso.avisos) == 1


def test_evento_sin_regla_e_invalido(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    assert registrar("x", campos(event_type="otro.evento")).resultado is uc.ResultadoEvento.SIN_REGLA
    r = registrar("sales.cortesia", campos(version="2"))
    assert r.resultado is uc.ResultadoEvento.VERSION_NO_SOPORTADA and "versión 2" in r.motivo
    r = registrar("sales.cortesia", campos(data=json.dumps({**DATA, "user_id": ""})))
    assert r.resultado is uc.ResultadoEvento.INVALIDO and "user_id" in r.motivo
    assert datos.notificaciones == {} and deps.aviso.avisos == []


def test_evento_con_plantilla_faltante_es_invalido(entorno):
    datos, deps = entorno
    del datos.plantillas["cortesia-emitida"]
    r = uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    assert r.resultado is uc.ResultadoEvento.INVALIDO and "no existe" in r.motivo
    assert datos.notificaciones == {}


def test_evento_se_registra_aunque_falle_el_aviso(entorno):
    datos, deps = entorno
    deps.aviso.falla = True
    assert uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos()).resultado is (
        uc.ResultadoEvento.REGISTRADA
    )
    assert uc.EntregarPendientes(deps)() == 1  # el sondeo la entrega igual


# --- EncolarEnvioDirecto --------------------------------------------------------------------------


def encolar(deps, clave="k-1", **cambios):
    pedido = {
        "cliente": "identity",
        "clave": clave,
        "plantilla_nombre": "completar-registro",
        "canal": Canal.EMAIL,
        "user_id": "u-1",
        "email": "persona@x.com",
        "parametros": {"link": LINK},
    }
    return uc.EncolarEnvioDirecto(deps)(**{**pedido, **cambios})


def test_envio_directo_se_encola_sin_enviar(entorno):
    datos, deps = entorno
    r = encolar(deps)
    assert set(r) == {"envio_id", "estado", "creada_en"} and r["estado"] == "pendiente"
    assert email(deps).enviados == [] and deps.aviso.avisos == [r["envio_id"]]
    n = datos.notificaciones[r["envio_id"]]
    assert (n.origen, n.cliente, n.canal, n.destino) == (Origen.DIRECTO, "identity", Canal.EMAIL, "persona@x.com")


def test_el_secreto_se_guarda_cifrado_y_redactado(entorno):
    datos, deps = entorno
    r = encolar(deps)
    n = datos.notificaciones[r["envio_id"]]
    assert n.parametros == {"link": REDACTADO}
    assert n.secretos_cifrados and b"token-secreto" not in n.secretos_cifrados
    assert deps.cifrador.descifrar(n.secretos_cifrados) == {"link": LINK}
    assert "token-secreto" not in repr(n.parametros)


def test_envio_directo_idempotente(entorno):
    datos, deps = entorno
    primera = encolar(deps)
    assert encolar(deps) == primera
    assert len(datos.notificaciones) == 1 and len(deps.aviso.avisos) == 1


def test_misma_clave_otro_cuerpo_es_conflicto(entorno):
    _, deps = entorno
    encolar(deps)
    with pytest.raises(Conflicto):
        encolar(deps, email="otra@x.com")
    with pytest.raises(Conflicto):
        encolar(deps, canal=Canal.SMS, email=None, telefono="+5492215550101")


def test_mismo_email_con_otro_formato_es_el_mismo_pedido(entorno):
    _, deps = entorno
    assert encolar(deps, email="persona@X.com") == encolar(deps, email="  persona@x.COM ")


@pytest.mark.parametrize(
    ("cambios", "mensaje", "campo"),
    [
        ({"plantilla_nombre": "no-existe"}, "no existe", "plantilla"),
        ({"plantilla_nombre": "cortesia-emitida", "canal": Canal.SMS, "telefono": "+5492215550101"}, "sms", None),
        ({"parametros": {}}, "link", "parametros"),
        ({"parametros": {"link": LINK, "otro": 1}}, "desconocidos", "parametros"),
        ({"email": "no-es-mail"}, "Email inválido", "destinatario.email"),
        ({"canal": Canal.SMS, "email": None, "telefono": "221-555"}, "E.164", "destinatario.telefono"),
    ],
)
def test_pedido_invalido_no_se_encola(entorno, cambios, mensaje, campo):
    datos, deps = entorno
    with pytest.raises(DatosInvalidos, match=mensaje) as exc:
        encolar(deps, **cambios)
    if campo:
        assert any(e.campo == campo for e in exc.value.errores)
    assert datos.notificaciones == {} and deps.aviso.avisos == []
    # la clave queda libre: el mismo cliente puede reintentar con un pedido válido
    assert encolar(deps)["estado"] == "pendiente"


def test_plantilla_inactiva_no_se_encola(entorno):
    datos, deps = entorno
    datos.plantillas["completar-registro"].activa = False
    with pytest.raises(DatosInvalidos, match="inactiva"):
        encolar(deps)


def test_envio_directo_se_encola_aunque_falle_el_aviso(entorno):
    datos, deps = entorno
    deps.aviso.falla = True
    r = encolar(deps)
    assert datos.notificaciones[r["envio_id"]].estado is EstadoNotificacion.PENDIENTE


# --- EntregarPendientes ---------------------------------------------------------------------------


def test_entrega_de_evento_resuelve_el_email_en_identity(entorno):
    datos, deps = entorno
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    assert uc.EntregarPendientes(deps)() == 1
    [enviado] = email(deps).enviados
    assert enviado.destino == "invitado@x.com" and "Recital X" in enviado.mensaje.asunto
    assert "cid:logo-tiketear" in enviado.mensaje.html
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.ENVIADA and n.intentos == 1 and n.plantilla_version == 1
    assert uc.EntregarPendientes(deps)() == 0  # no queda nada pendiente


def test_entrega_directa_por_email_descifra_y_borra_el_secreto(entorno):
    datos, deps = entorno
    r = encolar(deps)
    uc.EntregarPendientes(deps)()
    [enviado] = email(deps).enviados
    assert enviado.destino == "persona@x.com" and LINK in enviado.mensaje.texto and LINK in enviado.mensaje.html
    assert deps.directorio.consultas == []  # el destino vino en el pedido
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.ENVIADA and n.secretos_cifrados is None
    assert n.parametros == {"link": REDACTADO}


def test_entrega_por_sms(entorno):
    datos, deps = entorno
    r = encolar(deps, canal=Canal.SMS, email=None, telefono="+5492215550101")
    uc.EntregarPendientes(deps)()
    [enviado] = sms(deps).enviados
    assert enviado.destino == "+5492215550101"
    assert enviado.mensaje.texto.startswith("tiketeAR: ") and LINK in enviado.mensaje.texto
    assert email(deps).enviados == []
    assert datos.notificaciones[r["envio_id"]].estado is EstadoNotificacion.ENVIADA


def test_un_canal_caido_no_frena_al_otro(entorno):
    datos, deps = entorno
    sms(deps).siempre_falla = FallaTransitoria("gateway sms caído")
    r_sms = encolar(deps, clave="k-sms", canal=Canal.SMS, email=None, telefono="+5492215550101")
    deps.reloj.avanzar(1)
    r_mail = encolar(deps, clave="k-mail")
    assert uc.EntregarPendientes(deps)() == 2
    assert datos.notificaciones[r_mail["envio_id"]].estado is EstadoNotificacion.ENVIADA
    n_sms = datos.notificaciones[r_sms["envio_id"]]
    assert n_sms.estado is EstadoNotificacion.PENDIENTE and n_sms.ultimo_error == "gateway sms caído"
    assert n_sms.secretos_cifrados is not None  # todavía hace falta para el reintento


def test_falla_transitoria_reintenta_con_backoff_y_termina_fallida(entorno):
    datos, deps = entorno
    email(deps).siempre_falla = FallaTransitoria("smtp caído")
    r = encolar(deps)
    entregar = uc.EntregarPendientes(deps)
    assert entregar() == 1
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.PENDIENTE and n.intentos == 1 and n.ultimo_error == "smtp caído"
    assert entregar() == 0  # todavía no pasó el backoff
    deps.reloj.avanzar(30)
    entregar()
    deps.reloj.avanzar(60)
    entregar()
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.FALLIDA and n.intentos == 3 and n.secretos_cifrados is None


def test_vuelve_el_servidor_antes_de_agotar(entorno):
    datos, deps = entorno
    email(deps).fallas = [FallaTransitoria("timeout")]
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    entregar = uc.EntregarPendientes(deps)
    entregar()
    deps.reloj.avanzar(30)
    entregar()
    [n] = datos.notificaciones.values()
    assert n.estado is EstadoNotificacion.ENVIADA and n.intentos == 2


def test_destinatario_rechazado_falla_sin_reintentos(entorno):
    datos, deps = entorno
    email(deps).fallas = [FallaDefinitiva("destinatario_rechazado")]
    r = encolar(deps)
    uc.EntregarPendientes(deps)()
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.FALLIDA and n.ultimo_error == "destinatario_rechazado"
    assert n.intentos == 1 and n.secretos_cifrados is None


def test_destinatario_inexistente_en_identity(entorno):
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


def test_secreto_ilegible_falla_sin_reintentos(entorno):
    datos, deps = entorno
    r = encolar(deps)
    deps.cifrador.ilegible = True
    uc.EntregarPendientes(deps)()
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.FALLIDA and n.ultimo_error == "secreto_ilegible"
    assert n.secretos_cifrados is None and email(deps).enviados == []


def test_plantilla_que_cambio_y_ya_no_renderiza(entorno):
    datos, deps = entorno
    r = encolar(deps, clave="k-sms", canal=Canal.SMS, email=None, telefono="+5492215550101")
    datos.plantillas["completar-registro"].sms = None  # el admin le sacó la variante sms
    uc.EntregarPendientes(deps)()
    n = datos.notificaciones[r["envio_id"]]
    assert n.estado is EstadoNotificacion.FALLIDA and n.ultimo_error.startswith("plantilla_invalida: ")


def test_se_entrega_con_la_version_vigente_de_la_plantilla(entorno):
    datos, deps = entorno
    r = encolar(deps)
    p = datos.plantillas["completar-registro"]
    datos.plantillas["completar-registro"] = p.con_cambios(
        descripcion=p.descripcion,
        variables=p.variables,
        email=replace(p.email, asunto="Nuevo asunto"),
        sms=p.sms,
        activa=True,
        ahora=deps.reloj.ahora(),
        actor="admin",
    )
    uc.EntregarPendientes(deps)()
    assert email(deps).enviados[0].mensaje.asunto == "Nuevo asunto"
    assert datos.notificaciones[r["envio_id"]].plantilla_version == 2


def test_una_falla_no_frena_al_resto(entorno):
    datos, deps = entorno
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    registrar("sales.cortesia", campos("e-mala", data=json.dumps({**DATA, "user_id": "u-nadie"})))
    deps.reloj.avanzar(1)
    registrar("sales.cortesia", campos("e-buena"))
    assert uc.EntregarPendientes(deps)() == 2
    estados = {n.event_id: n.estado for n in datos.notificaciones.values()}
    assert estados == {"e-mala": EstadoNotificacion.FALLIDA, "e-buena": EstadoNotificacion.ENVIADA}
    assert [e.destino for e in email(deps).enviados] == ["invitado@x.com"]


# --- Consultas ------------------------------------------------------------------------------------


def test_consultar_y_ver(entorno):
    datos, deps = entorno
    r = encolar(deps)
    uc.EntregarPendientes(deps)()
    deps.reloj.avanzar(1)
    r_sms = encolar(deps, clave="k-sms", canal=Canal.SMS, email=None, telefono="+5492215550101")
    uc.RegistrarNotificacionDeEvento(deps)("sales.cortesia", campos())
    items, _ = uc.ConsultarEnvios(deps)(FiltroEnvios(estado=EstadoNotificacion.ENVIADA))
    assert [n.id for n in items] == [r["envio_id"]]
    items, _ = uc.ConsultarEnvios(deps)(FiltroEnvios(canal=Canal.SMS))
    assert [n.id for n in items] == [r_sms["envio_id"]]
    assert uc.VerEnvio(deps)(r["envio_id"]).plantilla == "completar-registro"
    with pytest.raises(NoEncontrado):
        uc.VerEnvio(deps)("no-existe")


# --- avisos de identity: varios destinatarios, sin aviso y plantilla inactiva ---------------------

SOLICITUD = {"solicitud_id": "s-1", "user_id": "u-ana", "rol": "event_owner", "servicio": "catalog", "referencia": None}


def evento_identity(event_type: str, event_id: str = "e-id-1", **data) -> dict[str, str]:
    return campos(event_id=event_id, event_type=event_type, data=json.dumps(data))


@pytest.fixture
def con_admins(entorno):
    datos, deps = entorno
    deps.directorio = DirectorioFake(
        {"u-ana": "ana@example.com", "u-a1": "admin1@x.com", "u-a2": "admin2@x.com"},
        nombres={"u-ana": "Ana"},
        admins=["u-a1", "u-a2"],
    )
    return datos, deps


def test_solicitud_nueva_registra_un_aviso_por_admin(con_admins):
    datos, deps = con_admins
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD)
    )
    assert r.resultado is uc.ResultadoEvento.REGISTRADA and len(r.notificacion_ids) == 2
    assert r.notificacion_id == r.notificacion_ids[0]
    ns = sorted(datos.notificaciones.values(), key=lambda n: n.user_id)
    assert [(n.user_id, n.plantilla, n.event_id) for n in ns] == [
        ("u-a1", "solicitud-rol-nueva", "e-id-1"),
        ("u-a2", "solicitud-rol-nueva", "e-id-1"),
    ]
    for n in ns:
        # el email de quien pide no queda legible: va cifrado con los secretos
        assert n.parametros == {
            "rol": "organizador de eventos",
            "servicio": "catalog",
            "link_solicitudes": "http://localhost:3001/admin/solicitudes",
            "solicitante_nombre": "Ana",
            "solicitante_email": REDACTADO,
        }
        assert deps.cifrador.descifrar(n.secretos_cifrados) == {"solicitante_email": "ana@example.com"}
    assert sorted(deps.aviso.avisos) == sorted(r.notificacion_ids)
    assert uc.EntregarPendientes(deps)() == 2
    assert sorted(e.destino for e in email(deps).enviados) == ["admin1@x.com", "admin2@x.com"]
    assert all("ana@example.com" in e.mensaje.texto for e in email(deps).enviados)


def test_solicitud_nueva_repetida_no_suma_avisos(con_admins):
    datos, deps = con_admins
    registrar = uc.RegistrarNotificacionDeEvento(deps)
    registrar("identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD))
    r = registrar("identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD))
    assert r.resultado is uc.ResultadoEvento.DUPLICADO
    assert len(datos.notificaciones) == 2 and len(deps.aviso.avisos) == 2


def test_solicitud_nueva_sin_admins(con_admins):
    datos, deps = con_admins
    deps.directorio.admins = []
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD)
    )
    assert r.resultado is uc.ResultadoEvento.SIN_AVISO and r.motivo == "no hay admins activos"
    assert datos.notificaciones == {} and deps.directorio.consultas == []  # sin admins no busca a quien pide


def test_solicitud_nueva_con_identity_caido_propaga_la_falla(con_admins):
    datos, deps = con_admins
    deps.directorio.caido = True
    with pytest.raises(FallaTransitoria):
        uc.RegistrarNotificacionDeEvento(deps)(
            "identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD)
        )
    assert datos.notificaciones == {}
    deps.directorio.caido = False  # al reprocesar, se avisa
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD)
    )
    assert r.resultado is uc.ResultadoEvento.REGISTRADA and len(datos.notificaciones) == 2


def test_solicitud_de_quien_no_existe_es_invalida(con_admins):
    datos, deps = con_admins
    data = {**SOLICITUD, "user_id": "u-borrado"}
    r = uc.RegistrarNotificacionDeEvento(deps)("identity.solicitud_rol", evento_identity("SolicitudRolCreada", **data))
    assert r.resultado is uc.ResultadoEvento.INVALIDO and "no existe" in r.motivo
    assert datos.notificaciones == {}


def test_quien_pide_sin_nombre_se_muestra_por_su_email(con_admins):
    datos, deps = con_admins
    deps.directorio.nombres = {}
    uc.RegistrarNotificacionDeEvento(deps)("identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD))
    assert {n.parametros["solicitante_nombre"] for n in datos.notificaciones.values()} == {"ana@example.com"}


@pytest.mark.parametrize(
    ("event_type", "data"),
    [
        ("UsuarioRegistrado", {"user_id": "u-ana", "nombre": "Ana", "origen": "sistema"}),
        ("RolAsignado", {"user_id": "u-ana", "rol": "event_owner", "solicitud_id": "s-1"}),
        ("RolRevocado", {"user_id": "u-ana", "rol": "customer"}),
        ("SolicitudRolCancelada", SOLICITUD),
    ],
)
def test_eventos_con_regla_que_no_avisan(con_admins, event_type, data):
    datos, deps = con_admins
    r = uc.RegistrarNotificacionDeEvento(deps)("identity.usuario", evento_identity(event_type, **data))
    assert r.resultado is uc.ResultadoEvento.SIN_AVISO and r.motivo is None
    assert datos.notificaciones == {}


def test_bienvenida_registrada_y_entregada(con_admins):
    datos, deps = con_admins
    deps.contexto_reglas = ContextoReglas("http://localhost:3001", catalog_ui_url="http://localhost:3002")
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.usuario", evento_identity("UsuarioRegistrado", user_id="u-ana", nombre="Ana", origen="registro")
    )
    assert r.resultado is uc.ResultadoEvento.REGISTRADA
    assert uc.EntregarPendientes(deps)() == 1
    [e] = email(deps).enviados
    assert e.destino == "ana@example.com" and "http://localhost:3002/events" in e.mensaje.texto


def test_plantilla_inactiva_no_registra_aviso(con_admins):
    datos, deps = con_admins
    datos.plantillas["bienvenida"] = replace(datos.plantillas["bienvenida"], activa=False)
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.usuario", evento_identity("UsuarioRegistrado", user_id="u-ana", nombre="Ana", origen="registro")
    )
    assert r.resultado is uc.ResultadoEvento.PLANTILLA_INACTIVA and "bienvenida" in r.motivo
    assert datos.notificaciones == {}


def test_un_aviso_invalido_deshace_los_demas_del_evento(con_admins):
    datos, deps = con_admins
    datos.plantillas["solicitud-rol-nueva"] = replace(datos.plantillas["solicitud-rol-nueva"], variables=())
    r = uc.RegistrarNotificacionDeEvento(deps)(
        "identity.solicitud_rol", evento_identity("SolicitudRolCreada", **SOLICITUD)
    )
    assert r.resultado is uc.ResultadoEvento.INVALIDO
    assert datos.notificaciones == {} and deps.aviso.avisos == []
