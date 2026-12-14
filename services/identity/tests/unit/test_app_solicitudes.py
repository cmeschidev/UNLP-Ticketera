"""Casos de uso de solicitudes de roles y sus cruces, con repositorios en memoria."""

import pytest
from fakes import crear_entorno

from identity.application.errors import Conflicto, DatosInvalidos, NoEncontrado, NoPermitido, SolicitudYaDecidida
from identity.application.solicitudes import (
    AprobarSolicitud,
    CancelarSolicitud,
    ConsultarSolicitud,
    ConsultarSolicitudPropia,
    ContarSolicitudesPendientes,
    ListarSolicitudes,
    ListarSolicitudesPropias,
    QuitarRolPorServicio,
    RechazarSolicitud,
    SolicitarRol,
)
from identity.application.use_cases import (
    AsignarRol,
    ConsultarCuenta,
    DesactivarUsuario,
    ReactivarUsuario,
    RegistrarCliente,
    RevocarRol,
)
from identity.domain.permisos import Actor

ADMIN = Actor.de("admin-id", {"admin"})
OTRO_ADMIN = Actor.de("admin-2", {"admin"})
IDENTITY_ADMIN = Actor.de("ia-id", {"identity:admin"})
LINK = "http://localhost:3002/owners/7"
OK = {"servicio": "catalog", "rol": "event_owner", "resumen": "Datos validados", "link": LINK, "referencia": "t-7"}


@pytest.fixture
def env():
    return crear_entorno()


def registrar(env, email="ana@example.com"):
    env.clock.avanzar(seconds=1)
    return RegistrarCliente(env.deps)(email=email, nombre="Ana", password="secreta123")


def pedir(env, usuario_id, **cambios):
    env.clock.avanzar(seconds=1)
    return SolicitarRol(env.deps)(**{**OK, "usuario_id": usuario_id, **cambios})


def roles(env, usuario_id):
    return ConsultarCuenta(env.deps)(usuario_id).roles


def asignar(env, usuario_id, rol, actor=ADMIN):
    return AsignarRol(env.deps)(actor=actor, usuario_id=usuario_id, rol=rol)


def tipos(env):
    return [e.event_type for e in env.eventos() if e.event_type != "UsuarioRegistrado"]


# --- Crear y reenviar --------------------------------------------------------------------------


def test_solicitar(env):
    ana = registrar(env)

    r = pedir(env, ana.id)

    assert r.nueva and r.solicitud.estado == "pendiente" and r.solicitud.servicio == "catalog"
    assert r.solicitud.user_id == ana.id and r.solicitud.referencia == "t-7"
    assert tipos(env) == ["SolicitudRolCreada"] and roles(env, ana.id) == ["customer"]


@pytest.mark.parametrize(
    ("servicio", "rol"),
    [("catalog", "payments:operador"), ("catalog", "admin"), ("catalog", "customer"), ("sales", "event_owner")],
)
def test_rol_no_habilitado(env, servicio, rol):
    ana = registrar(env)

    with pytest.raises(NoPermitido):
        pedir(env, ana.id, servicio=servicio, rol=rol)
    assert env.store.solicitudes == {}


def test_rol_no_habilitado_no_revela_si_la_cuenta_existe(env):
    with pytest.raises(NoPermitido):
        pedir(env, "no-existe", rol="payments:operador")


def test_otro_rol_por_configuracion(env):
    ana = registrar(env)
    assert pedir(env, ana.id, servicio="payments", rol="payments:operador").nueva


def test_usuario_inexistente(env):
    with pytest.raises(NoEncontrado):
        pedir(env, "no-existe")


def test_cuenta_inactiva(env):
    ana = registrar(env)
    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=ana.id)

    with pytest.raises(Conflicto):
        pedir(env, ana.id)


def test_usuario_que_ya_tiene_el_rol(env):
    ana = registrar(env)
    asignar(env, ana.id, "event_owner")

    with pytest.raises(Conflicto):
        pedir(env, ana.id)
    assert env.store.solicitudes == {}


@pytest.mark.parametrize(
    "cambios", [{"resumen": ""}, {"link": "https://evil.example"}, {"referencia": ""}, {"rol": "superuser"}]
)
def test_datos_invalidos(env, cambios):
    ana = registrar(env)

    with pytest.raises(DatosInvalidos) as exc:
        pedir(env, ana.id, **cambios)
    assert set(exc.value.errores) == set(cambios)
    assert env.store.solicitudes == {} and tipos(env) == []


def test_reenvio_actualiza_la_misma(env):
    ana = registrar(env)
    primera = pedir(env, ana.id).solicitud

    r = pedir(env, ana.id, resumen="Datos corregidos", referencia=None)

    assert not r.nueva and r.solicitud.id == primera.id
    assert r.solicitud.resumen == "Datos corregidos" and r.solicitud.referencia is None
    assert r.solicitud.actualizada_en > primera.actualizada_en and r.solicitud.creada_en == primera.creada_en
    assert len(env.store.solicitudes) == 1 and tipos(env) == ["SolicitudRolCreada"]


def test_reenvio_invalido_no_cambia_la_pendiente(env):
    ana = registrar(env)
    primera = pedir(env, ana.id).solicitud

    with pytest.raises(DatosInvalidos):
        pedir(env, ana.id, link="javascript:alert(1)")
    assert ConsultarSolicitudPropia(env.deps)(servicio="catalog", solicitud_id=primera.id) == primera


def test_pendiente_de_otro_servicio(env):
    env.deps.roles_administrados = {"catalog": frozenset({"event_owner"}), "otro": frozenset({"event_owner"})}
    ana = registrar(env)
    primera = pedir(env, ana.id).solicitud

    with pytest.raises(Conflicto):
        pedir(env, ana.id, servicio="otro")
    assert ConsultarSolicitudPropia(env.deps)(servicio="catalog", solicitud_id=primera.id) == primera


@pytest.mark.parametrize("final", ["rechazar", "cancelar"])
def test_nueva_solicitud_despues_de_un_estado_final(env, final):
    ana = registrar(env)
    primera = pedir(env, ana.id).solicitud
    if final == "rechazar":
        RechazarSolicitud(env.deps)(actor=ADMIN, solicitud_id=primera.id)
    else:
        CancelarSolicitud(env.deps)(servicio="catalog", solicitud_id=primera.id)

    segunda = pedir(env, ana.id)

    assert segunda.nueva and segunda.solicitud.id != primera.id and len(env.store.solicitudes) == 2


# --- Cancelar y consultar (servicio) -----------------------------------------------------------


def test_cancelar_y_repetir(env):
    sid = pedir(env, registrar(env).id).solicitud.id
    cancelar = CancelarSolicitud(env.deps)

    assert cancelar(servicio="catalog", solicitud_id=sid).estado == "cancelada"
    assert cancelar(servicio="catalog", solicitud_id=sid).estado == "cancelada"
    assert tipos(env) == ["SolicitudRolCreada", "SolicitudRolCancelada"]


@pytest.mark.parametrize("caso", [CancelarSolicitud, ConsultarSolicitudPropia])
@pytest.mark.parametrize("ajena", [True, False])
def test_ajena_o_inexistente(env, caso, ajena):
    sid = pedir(env, registrar(env).id).solicitud.id

    with pytest.raises(NoEncontrado):
        caso(env.deps)(servicio="payments" if ajena else "catalog", solicitud_id=sid if ajena else "no-existe")
    assert env.store.solicitudes[sid].pendiente


@pytest.mark.parametrize(("decidir", "estado"), [(AprobarSolicitud, "aprobada"), (RechazarSolicitud, "rechazada")])
def test_cancelar_una_ya_decidida(env, decidir, estado):
    sid = pedir(env, registrar(env).id).solicitud.id
    decidir(env.deps)(actor=ADMIN, solicitud_id=sid)

    with pytest.raises(SolicitudYaDecidida) as exc:
        CancelarSolicitud(env.deps)(servicio="catalog", solicitud_id=sid)
    assert exc.value.estado == estado == env.store.solicitudes[sid].estado


def test_listar_propias(env):
    ana, beto = registrar(env), registrar(env, "beto@example.com")
    de_ana = pedir(env, ana.id).solicitud
    de_beto = pedir(env, beto.id).solicitud
    pedir(env, ana.id, servicio="payments", rol="payments:operador")
    RechazarSolicitud(env.deps)(actor=ADMIN, solicitud_id=de_beto.id)
    listar = ListarSolicitudesPropias(env.deps)

    assert {s.id for s in listar(servicio="catalog").items} == {de_ana.id, de_beto.id}
    assert [s.id for s in listar(servicio="catalog", estado="rechazada").items] == [de_beto.id]
    assert [s.id for s in listar(servicio="catalog", usuario_id=ana.id).items] == [de_ana.id]
    assert listar(servicio="catalog", rol="payments:operador").total == 0
    pagina = listar(servicio="catalog", page=2, size=1)
    assert pagina.total == 2 and len(pagina.items) == 1 and pagina.page == 2
    assert listar(servicio="catalog", size=500).size == 100
    assert not hasattr(listar(servicio="catalog").items[0], "email")


# --- Baja por el servicio ----------------------------------------------------------------------


def quitar(env, usuario_id, rol="event_owner", servicio="catalog"):
    return QuitarRolPorServicio(env.deps)(servicio=servicio, actor_id=f"svc:{servicio}", usuario_id=usuario_id, rol=rol)


@pytest.mark.parametrize("con_solicitud", [True, False])
def test_quitar_un_rol_habilitado(env, con_solicitud):
    ana = registrar(env)
    if con_solicitud:
        sid = pedir(env, ana.id).solicitud.id
        AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)
    else:
        asignar(env, ana.id, "event_owner")

    r = quitar(env, ana.id)

    assert r.revocado and roles(env, ana.id) == ["customer"]  # vuelve a ser cliente
    [evento] = [e for e in env.eventos("RolRevocado") if e.data["rol"] == "event_owner"]
    assert evento.data == {"user_id": ana.id, "rol": "event_owner", "revocado_por": "svc:catalog"}
    devuelto = env.eventos("RolAsignado")[-1]
    assert devuelto.data == {"user_id": ana.id, "rol": "customer", "asignado_por": "svc:catalog"}
    if con_solicitud:
        assert env.store.solicitudes[sid].estado == "aprobada"
        assert pedir(env, ana.id).nueva


def test_quitar_un_rol_que_no_tiene(env):
    ana = registrar(env)

    assert quitar(env, ana.id).revocado is False
    assert env.eventos("RolRevocado") == []


def test_quitar_dos_veces(env):
    ana = registrar(env)
    asignar(env, ana.id, "event_owner")

    assert [quitar(env, ana.id).revocado, quitar(env, ana.id).revocado] == [True, False]
    assert len([e for e in env.eventos("RolRevocado") if e.data["rol"] == "event_owner"]) == 1


@pytest.mark.parametrize("rol", ["admin", "customer", "payments:operador", "identity:admin"])
def test_quitar_un_rol_no_habilitado(env, rol):
    ana = registrar(env)
    asignar(env, ana.id, rol)

    with pytest.raises(NoPermitido):
        quitar(env, ana.id, rol=rol)
    assert rol in roles(env, ana.id)


def test_quitar_a_un_inexistente_o_con_rol_invalido(env):
    with pytest.raises(NoEncontrado):
        quitar(env, "no-existe")
    with pytest.raises(DatosInvalidos):
        quitar(env, "no-existe", rol="superuser")


def test_quitar_a_una_cuenta_inactiva_y_a_un_admin(env):
    ana = registrar(env)
    asignar(env, ana.id, "event_owner")
    asignar(env, ana.id, "admin")
    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=ana.id)

    assert quitar(env, ana.id).revocado
    assert roles(env, ana.id) == ["admin"]  # le queda admin: no vuelve a ser cliente


# --- Decidir -----------------------------------------------------------------------------------


def test_aprobar(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id

    vista = AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)

    assert vista.estado == "aprobada" and vista.decidida_por == ADMIN.id and vista.decidida_en
    assert vista.email == "ana@example.com" and vista.puede_decidir is False
    assert roles(env, ana.id) == ["event_owner"]
    assert tipos(env) == ["SolicitudRolCreada", "SolicitudRolAprobada", "RolAsignado", "RolRevocado"]
    assert env.eventos("RolAsignado")[0].data["asignado_por"] == ADMIN.id
    assert env.eventos("RolAsignado")[0].data["solicitud_id"] == sid
    assert env.eventos("RolRevocado")[0].data == {
        "user_id": ana.id,
        "rol": "customer",
        "revocado_por": ADMIN.id,
        "solicitud_id": sid,
    }


def test_rechazar(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id

    vista = RechazarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)

    assert vista.estado == "rechazada" and vista.decidida_por == ADMIN.id
    assert roles(env, ana.id) == ["customer"] and tipos(env) == ["SolicitudRolCreada", "SolicitudRolRechazada"]


def test_aprobar_si_ya_tiene_el_rol_no_repite_el_evento(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id
    env.store.usuarios[ana.id].roles.add("event_owner")

    assert AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid).estado == "aprobada"
    assert env.eventos("RolAsignado") == []


@pytest.mark.parametrize("primera", [AprobarSolicitud, RechazarSolicitud])
@pytest.mark.parametrize("segunda", [AprobarSolicitud, RechazarSolicitud])
def test_decidir_una_ya_decidida(env, primera, segunda):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id
    estado = primera(env.deps)(actor=ADMIN, solicitud_id=sid).estado
    antes, antes_roles = tipos(env), roles(env, ana.id)

    with pytest.raises(SolicitudYaDecidida) as exc:
        segunda(env.deps)(actor=OTRO_ADMIN, solicitud_id=sid)

    assert exc.value.estado == estado and tipos(env) == antes and roles(env, ana.id) == antes_roles


def test_decidir_una_cancelada(env):
    sid = pedir(env, registrar(env).id).solicitud.id
    CancelarSolicitud(env.deps)(servicio="catalog", solicitud_id=sid)

    with pytest.raises(SolicitudYaDecidida) as exc:
        AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)
    assert exc.value.estado == "cancelada"


@pytest.mark.parametrize("caso", [AprobarSolicitud, RechazarSolicitud, ConsultarSolicitud])
def test_solicitud_inexistente(env, caso):
    with pytest.raises(NoEncontrado):
        caso(env.deps)(actor=ADMIN, solicitud_id="no-existe")


@pytest.mark.parametrize("caso", [AprobarSolicitud, RechazarSolicitud])
def test_identity_admin_decide_una_comun(env, caso):
    sid = pedir(env, registrar(env).id).solicitud.id
    assert caso(env.deps)(actor=IDENTITY_ADMIN, solicitud_id=sid).decidida_por == IDENTITY_ADMIN.id


@pytest.mark.parametrize("caso", [AprobarSolicitud, RechazarSolicitud])
def test_identity_admin_no_decide_un_rol_de_administracion(env, caso):
    env.deps.roles_administrados = {"payments": frozenset({"payments:admin"})}
    sid = pedir(env, registrar(env).id, servicio="payments", rol="payments:admin").solicitud.id

    with pytest.raises(NoPermitido):
        caso(env.deps)(actor=IDENTITY_ADMIN, solicitud_id=sid)
    assert env.store.solicitudes[sid].pendiente
    assert caso(env.deps)(actor=ADMIN, solicitud_id=sid).estado != "pendiente"


@pytest.mark.parametrize("rol", ["admin", "identity:admin"])
def test_identity_admin_no_decide_sobre_la_cuenta_de_un_administrador(env, rol):
    ana = registrar(env)
    asignar(env, ana.id, rol)
    sid = pedir(env, ana.id).solicitud.id

    with pytest.raises(NoPermitido):
        AprobarSolicitud(env.deps)(actor=IDENTITY_ADMIN, solicitud_id=sid)
    assert "event_owner" not in roles(env, ana.id)


def test_identity_admin_no_se_entera_del_estado_de_lo_que_no_puede_decidir(env):
    ana = registrar(env)
    asignar(env, ana.id, "admin")
    sid = pedir(env, ana.id).solicitud.id
    RechazarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)

    with pytest.raises(NoPermitido):  # 403 antes que 409
        AprobarSolicitud(env.deps)(actor=IDENTITY_ADMIN, solicitud_id=sid)


def test_identity_admin_decide_su_propia_solicitud(env):
    ia = registrar(env)
    asignar(env, ia.id, "identity:admin")
    sid = pedir(env, ia.id).solicitud.id

    AprobarSolicitud(env.deps)(actor=Actor.de(ia.id, {"identity:admin"}), solicitud_id=sid)
    assert "event_owner" in roles(env, ia.id)


def test_listar_y_contar_para_administradores(env):
    ana, beto = registrar(env), registrar(env, "beto@example.com")
    asignar(env, beto.id, "admin")
    de_ana, de_beto = pedir(env, ana.id).solicitud, pedir(env, beto.id).solicitud
    operador = pedir(env, ana.id, servicio="payments", rol="payments:operador").solicitud
    RechazarSolicitud(env.deps)(actor=ADMIN, solicitud_id=operador.id)
    listar = ListarSolicitudes(env.deps)

    pendientes = listar(actor=IDENTITY_ADMIN, estado="pendiente")
    assert [(s.id, s.email, s.puede_decidir) for s in pendientes.items] == [
        (de_ana.id, "ana@example.com", True),
        (de_beto.id, "beto@example.com", False),
    ]
    assert all(s.puede_decidir for s in listar(actor=ADMIN, estado="pendiente").items)
    [rechazada] = listar(actor=ADMIN, estado="rechazada").items
    assert rechazada.decidida_por == ADMIN.id and not rechazada.puede_decidir
    assert rechazada.decidida_por_email is None  # el actor del test no es una cuenta registrada
    AprobarSolicitud(env.deps)(actor=Actor.de(beto.id, {"admin"}), solicitud_id=de_ana.id)
    [aprobada] = listar(actor=ADMIN, estado="aprobada").items
    assert aprobada.decidida_por_email == "beto@example.com"
    assert [s.id for s in listar(actor=ADMIN, rol="payments:operador").items] == [operador.id]
    assert listar(actor=ADMIN).total == 3
    assert ContarSolicitudesPendientes(env.deps)() == 1
    assert ConsultarSolicitud(env.deps)(actor=ADMIN, solicitud_id=de_ana.id).nombre == "Ana"


# --- Cruces con las operaciones existentes -------------------------------------------------------


def test_asignar_cierra_la_pendiente_de_ese_rol(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id
    otra = pedir(env, ana.id, servicio="payments", rol="payments:operador").solicitud.id

    asignar(env, ana.id, "event_owner")

    s = env.store.solicitudes[sid]
    assert s.estado == "aprobada" and s.decidida_por == ADMIN.id and env.store.solicitudes[otra].pendiente
    assert tipos(env)[-3:] == ["RolAsignado", "RolRevocado", "SolicitudRolAprobada"]
    assert [e.data["solicitud_id"] for e in env.eventos("RolAsignado") + env.eventos("RolRevocado")] == [sid, sid]


def test_asignar_sin_solicitud_no_crea_ninguna(env):
    ana = registrar(env)
    asignar(env, ana.id, "event_owner")
    assert env.store.solicitudes == {} and tipos(env) == ["RolAsignado", "RolRevocado"]
    assert all("solicitud_id" not in e.data for e in env.eventos("RolAsignado") + env.eventos("RolRevocado"))


def test_revocar_un_rol_no_lleva_solicitud(env):
    ana = registrar(env)
    asignar(env, ana.id, "event_owner")

    RevocarRol(env.deps)(actor=ADMIN, usuario_id=ana.id, rol="event_owner")

    assert all("solicitud_id" not in e.data for e in env.eventos("RolRevocado") + env.eventos("RolAsignado"))


def test_asignar_un_rol_que_ya_tiene_igual_cierra_la_pendiente(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id
    env.store.usuarios[ana.id].roles.add("event_owner")

    asignar(env, ana.id, "event_owner")

    assert env.store.solicitudes[sid].estado == "aprobada" and env.eventos("RolAsignado") == []


def test_desactivar_rechaza_las_pendientes_y_reactivar_no_las_recupera(env):
    ana = registrar(env)
    ids = [pedir(env, ana.id).solicitud.id]
    ids.append(pedir(env, ana.id, servicio="payments", rol="payments:operador").solicitud.id)

    DesactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=ana.id)
    ReactivarUsuario(env.deps)(actor_id=ADMIN.id, usuario_id=ana.id)

    assert {env.store.solicitudes[i].estado for i in ids} == {"rechazada"}
    assert {env.store.solicitudes[i].decidida_por for i in ids} == {ADMIN.id}
    assert tipos(env)[2:] == ["UsuarioDesactivado", *["SolicitudRolRechazada"] * 2, "UsuarioReactivado"]


def test_revocar_no_toca_solicitudes(env):
    ana = registrar(env)
    sid = pedir(env, ana.id).solicitud.id
    AprobarSolicitud(env.deps)(actor=ADMIN, solicitud_id=sid)

    RevocarRol(env.deps)(actor=ADMIN, usuario_id=ana.id, rol="event_owner")

    assert env.store.solicitudes[sid].estado == "aprobada" and roles(env, ana.id) == ["customer"]


# --- Límites de identity:admin sobre los roles -------------------------------------------------


@pytest.mark.parametrize("rol", ["event_owner", "catalog:moderator"])
def test_identity_admin_asigna_y_quita_roles_comunes(env, rol):
    ana = registrar(env)

    assert rol in asignar(env, ana.id, rol, IDENTITY_ADMIN).roles
    assert rol not in RevocarRol(env.deps)(actor=IDENTITY_ADMIN, usuario_id=ana.id, rol=rol).roles


@pytest.mark.parametrize("propia", [True, False])
@pytest.mark.parametrize("rol", ["admin", "identity:admin", "payments:admin"])
def test_identity_admin_no_asigna_roles_de_administracion(env, rol, propia):
    ana = registrar(env)
    actor = Actor.de(ana.id if propia else "ia-id", {"identity:admin"})

    with pytest.raises(NoPermitido):
        asignar(env, ana.id, rol, actor)
    assert roles(env, ana.id) == ["customer"] and tipos(env) == []


@pytest.mark.parametrize("rol", ["admin", "identity:admin", "payments:admin"])
def test_identity_admin_no_quita_roles_de_administracion(env, rol):
    ana = registrar(env)
    asignar(env, ana.id, rol)

    with pytest.raises(NoPermitido):
        RevocarRol(env.deps)(actor=IDENTITY_ADMIN, usuario_id=ana.id, rol=rol)
    assert rol in roles(env, ana.id)


@pytest.mark.parametrize("cuenta", ["admin", "identity:admin"])
@pytest.mark.parametrize("caso", [AsignarRol, RevocarRol])
def test_identity_admin_no_toca_cuentas_de_administradores(env, caso, cuenta):
    ana = registrar(env)
    asignar(env, ana.id, cuenta)

    with pytest.raises(NoPermitido):
        caso(env.deps)(actor=IDENTITY_ADMIN, usuario_id=ana.id, rol="customer")


def test_identity_admin_modifica_su_propia_cuenta_con_roles_comunes(env):
    ia = registrar(env)
    asignar(env, ia.id, "identity:admin")

    assert "event_owner" in asignar(env, ia.id, "event_owner", Actor.de(ia.id, {"identity:admin"})).roles


def test_administrador_de_otro_servicio_no_asigna(env):
    ana = registrar(env)
    with pytest.raises(NoPermitido):
        asignar(env, ana.id, "event_owner", Actor.de("x", {"payments:admin"}))


def test_permisos_se_miran_despues_de_que_la_cuenta_existe(env):
    with pytest.raises(NoEncontrado):
        asignar(env, "no-existe", "admin", IDENTITY_ADMIN)
