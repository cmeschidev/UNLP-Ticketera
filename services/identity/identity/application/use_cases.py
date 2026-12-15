"""Casos de uso de identity. Orquestan el dominio a través de los puertos.

Cada caso de uso que cambia un `Usuario` registra su evento en el outbox, dentro de la misma
unidad de trabajo, solo si la escritura condicional cambió una fila.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from functools import cached_property
from typing import Protocol

from identity.application.errors import (
    ClienteInvalido,
    Conflicto,
    CredencialesInvalidas,
    DatosInvalidos,
    LimiteExcedido,
    NoEncontrado,
    NoPermitido,
    SesionInvalida,
)
from identity.application.ports import (
    AccessToken,
    Clock,
    LimitadorNoDisponible,
    Notificador,
    PasswordHasher,
    RateLimiter,
    TokenIssuer,
)
from identity.application.roles import aplicar_cambios_de_roles
from identity.application.views import Pagina, SesionEmitida, UsuarioView
from identity.domain.cliente_servicio import CLIENT_ID, CLIENT_ID_MAX, ClienteDeServicio
from identity.domain.errors import DatoInvalido, OperacionNoPermitida
from identity.domain.events import ORIGEN_SISTEMA
from identity.domain.permisos import Actor, puede_administrar_rol
from identity.domain.repositories import EmailDuplicado, FiltroUsuarios, UnitOfWork
from identity.domain.sesion import SesionRefresh, TipoRenovacion, hash_refresh
from identity.domain.usuario import ROLES_EXCLUYENTES, Usuario, validar_nombre
from identity.domain.values import ADMIN, CUSTOMER, EVENT_OWNER, Email, Rol, validar_password
from ticketera_logging import get_logger

log = get_logger("identity.application")

SISTEMA = "sistema"  # actor de los cambios que hace identity al arrancar
TAMANIO_MAXIMO_PAGINA = 100


@dataclass
class Dependencias:
    uow: Callable[[], UnitOfWork]
    hasher: PasswordHasher
    tokens: TokenIssuer
    limiter: RateLimiter
    clock: Clock
    refresh_ttl: timedelta = timedelta(days=7)
    gracia: timedelta = timedelta(seconds=30)
    # Roles que cada cliente de servicio puede pedir y quitar, y orígenes de los links de detalle
    roles_administrados: Mapping[str, frozenset[str]] = field(default_factory=dict)
    origenes_permitidos: frozenset[str] = frozenset()
    # Recuperación de contraseña: quién manda el mail y a qué página lleva el link
    notificador: Notificador | None = None
    url_restablecer: str = "http://localhost:3001/restablecer"


class _CasoDeUso:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps


def _buscar(uow: UnitOfWork, usuario_id: str) -> Usuario:
    usuario = uow.usuarios.por_id(usuario_id)
    if usuario is None:
        raise NoEncontrado("No existe el usuario")
    return usuario


def _buscar_bloqueado(uow: UnitOfWork, usuario_id: str) -> Usuario:
    """Como `_buscar`, con la cuenta bloqueada: lo usan las operaciones que cambian roles o estado."""
    usuario = uow.usuarios.por_id_bloqueado(usuario_id)
    if usuario is None:
        raise NoEncontrado("No existe el usuario")
    return usuario


def _exigir_permiso(actor: Actor, rol: Rol, usuario: Usuario) -> None:
    if not puede_administrar_rol(actor, rol.valor, usuario.id, usuario.roles):
        raise NoPermitido("No podés administrar ese rol en esta cuenta")


def _rol(raw: str) -> Rol:
    try:
        return Rol.crear(raw)
    except DatoInvalido as exc:
        raise DatosInvalidos({exc.campo: exc.mensaje}) from None


# --- Cuentas -----------------------------------------------------------------------------------


class RegistrarCliente(_CasoDeUso):
    def __call__(self, *, email: str, nombre: str, password: str) -> UsuarioView:
        errores: dict[str, str] = {}
        valores = {}
        for campo, validar in (
            ("email", lambda: Email.crear(email)),
            ("nombre", lambda: validar_nombre(nombre)),
            ("password", lambda: validar_password(password)),
        ):
            try:
                valores[campo] = validar()
            except DatoInvalido as exc:
                errores[exc.campo] = exc.mensaje
        if errores:
            raise DatosInvalidos(errores)

        email_vo: Email = valores["email"]
        with self.deps.uow() as uow:
            if uow.usuarios.por_email(email_vo) is not None:
                raise Conflicto("Ya existe una cuenta con ese email")
        usuario, evento = Usuario.registrar(
            email=email_vo, nombre=nombre, password_hash=self.deps.hasher.hash(password), ahora=self.deps.clock.ahora()
        )
        with self.deps.uow() as uow:
            try:
                uow.usuarios.agregar(usuario)
            except EmailDuplicado:
                raise Conflicto("Ya existe una cuenta con ese email") from None
            uow.outbox.registrar(evento)
            uow.commit()
        log.info("usuario_registrado", registrado_id=usuario.id)
        return UsuarioView.de(usuario)


class ConsultarCuenta(_CasoDeUso):
    def __call__(self, usuario_id: str) -> UsuarioView:
        with self.deps.uow() as uow:
            return UsuarioView.de(_buscar(uow, usuario_id))


class ListarUsuarios(_CasoDeUso):
    def __call__(self, *, email: str | None = None, rol: str | None = None, page: int = 1, size: int = 20) -> Pagina:
        page = max(1, page)
        size = min(max(1, size), TAMANIO_MAXIMO_PAGINA)
        filtro = FiltroUsuarios(email=(email or "").strip().lower() or None, rol=rol or None, page=page, size=size)
        with self.deps.uow() as uow:
            items, total = uow.usuarios.listar(filtro)
            return Pagina(items=[UsuarioView.de(u) for u in items], page=page, size=size, total=total)


# --- Roles y estado (admin) --------------------------------------------------------------------


class AsignarRol(_CasoDeUso):
    """Asigna el rol y, si había una solicitud pendiente de ese rol, la cierra como aprobada."""

    def __call__(self, *, actor: Actor, usuario_id: str, rol: str) -> UsuarioView:
        rol_vo = _rol(rol)
        with self.deps.uow() as uow:
            usuario = _buscar_bloqueado(uow, usuario_id)
            _exigir_permiso(actor, rol_vo, usuario)
            ahora = self.deps.clock.ahora()
            # La solicitud pendiente se busca antes: si la asignación la cierra, los eventos de roles
            # llevan su id (notificaciones avisa una sola vez, por la aprobación).
            pendiente = uow.solicitudes.pendiente(usuario.id, rol_vo.valor)
            try:
                cambios = usuario.asignar_rol(
                    rol_vo, por=actor.id, ahora=ahora, solicitud_id=pendiente.id if pendiente else None
                )
            except OperacionNoPermitida as exc:
                raise Conflicto(str(exc)) from None
            aplicar_cambios_de_roles(uow, usuario.id, cambios)
            if pendiente is not None:
                uow.outbox.registrar(pendiente.aprobar(por=actor.id, ahora=ahora))
                uow.solicitudes.guardar(pendiente)
            uow.commit()
            return UsuarioView.de(usuario)


class RevocarRol(_CasoDeUso):
    def __call__(self, *, actor: Actor, usuario_id: str, rol: str) -> UsuarioView:
        rol_vo = _rol(rol)
        with self.deps.uow() as uow:
            usuario = _buscar_bloqueado(uow, usuario_id)
            _exigir_permiso(actor, rol_vo, usuario)
            try:
                cambios = usuario.revocar_rol(rol_vo, por=actor.id, ahora=self.deps.clock.ahora())
            except OperacionNoPermitida as exc:
                raise Conflicto(str(exc)) from None
            aplicar_cambios_de_roles(uow, usuario.id, cambios)
            uow.commit()
            return UsuarioView.de(usuario)


class DesactivarUsuario(_CasoDeUso):
    """Marca la cuenta inactiva, revoca sus sesiones y rechaza sus solicitudes de roles pendientes,
    en la misma transacción."""

    def __call__(self, *, actor_id: str, usuario_id: str) -> UsuarioView:
        with self.deps.uow() as uow:
            usuario = _buscar_bloqueado(uow, usuario_id)
            ahora = self.deps.clock.ahora()
            try:
                evento = usuario.desactivar(por=actor_id, ahora=ahora)
            except OperacionNoPermitida as exc:
                raise Conflicto(str(exc)) from None
            if evento is not None and uow.usuarios.cambiar_activo(usuario.id, False):
                uow.outbox.registrar(evento)
            uow.sesiones.revocar_de_usuario(usuario.id, ahora)
            for solicitud in uow.solicitudes.pendientes_de(usuario.id):
                uow.outbox.registrar(solicitud.rechazar(por=actor_id, ahora=ahora))
                uow.solicitudes.guardar(solicitud)
            uow.commit()
            return UsuarioView.de(usuario)


class ReactivarUsuario(_CasoDeUso):
    def __call__(self, *, actor_id: str, usuario_id: str) -> UsuarioView:
        with self.deps.uow() as uow:
            usuario = _buscar_bloqueado(uow, usuario_id)
            evento = usuario.reactivar(por=actor_id, ahora=self.deps.clock.ahora())
            if evento is not None and uow.usuarios.cambiar_activo(usuario.id, True):
                uow.outbox.registrar(evento)
            uow.commit()
            return UsuarioView.de(usuario)


# --- Sesiones ----------------------------------------------------------------------------------


class IniciarSesion(_CasoDeUso):
    """Login: rate limit antes de verificar, y el mismo error para los tres casos de fallo."""

    @cached_property
    def _hash_fijo(self) -> str:
        # Si el email no existe se verifica contra este hash: el tiempo de respuesta no revela nada.
        return self.deps.hasher.hash("contraseña-inexistente-para-igualar-tiempos")

    def __call__(self, *, email: str, password: str, ip: str) -> SesionEmitida:
        clave_email = (email or "").strip().lower()
        try:
            retry_after = self.deps.limiter.registrar_intento(ip, clave_email)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")
            retry_after = None
        if retry_after is not None:
            log.warning("login_limitado")
            raise LimiteExcedido(retry_after)

        try:
            email_vo = Email.crear(email)
        except DatoInvalido:
            email_vo = None

        with self.deps.uow() as uow:
            usuario = uow.usuarios.por_email(email_vo) if email_vo else None
            if usuario is None:
                self.deps.hasher.verify(self._hash_fijo, password or "")
                valido = False
            else:
                valido = self.deps.hasher.verify(usuario.password_hash, password or "") and usuario.activo
            if not valido:
                self._fallo(clave_email)
                raise CredencialesInvalidas()

            sesion, token, valor = SesionRefresh.iniciar(
                usuario.id, ahora=self.deps.clock.ahora(), ttl=self.deps.refresh_ttl
            )
            uow.sesiones.agregar(sesion, token)
            uow.commit()

        log.info("login_exitoso", sesion_id=sesion.id)
        access = self.deps.tokens.emitir(usuario.id, usuario.roles)
        return SesionEmitida(usuario.id, access, valor, frozenset(usuario.roles))

    def _fallo(self, clave_email: str) -> None:
        log.info("login_fallido")
        try:
            self.deps.limiter.registrar_fallo(clave_email)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")


class RenovarSesion(_CasoDeUso):
    def __call__(self, refresh: str | None) -> SesionEmitida:
        if not refresh:
            raise SesionInvalida()
        ahora = self.deps.clock.ahora()
        with self.deps.uow() as uow:
            encontrado = uow.sesiones.token_para_renovar(hash_refresh(refresh))
            if encontrado is None:
                raise SesionInvalida()
            sesion, token = encontrado
            usuario = uow.usuarios.por_id(sesion.usuario_id)
            if usuario is None or not usuario.activo:
                raise SesionInvalida()

            renovacion = sesion.renovar(token, ahora=ahora, ttl=self.deps.refresh_ttl, gracia=self.deps.gracia)
            uow.sesiones.guardar_renovacion(sesion, token, renovacion.nuevo_token)
            uow.commit()

        if renovacion.tipo is TipoRenovacion.REUSO:
            log.warning("refresh_reuse_detected", sesion_id=sesion.id, afectado_id=usuario.id)
        if not renovacion.emite_access:
            raise SesionInvalida()
        access = self.deps.tokens.emitir(usuario.id, usuario.roles)
        return SesionEmitida(usuario.id, access, renovacion.valor, frozenset(usuario.roles))


class CerrarSesion(_CasoDeUso):
    def __call__(self, refresh: str | None) -> None:
        if not refresh:
            return
        with self.deps.uow() as uow:
            if uow.sesiones.revocar_por_token(hash_refresh(refresh), self.deps.clock.ahora()):
                log.info("logout")
            uow.commit()


# --- Arranque ----------------------------------------------------------------------------------


class _AsegurarUsuario(_CasoDeUso):
    def _asegurar(
        self,
        *,
        email: str,
        password: str,
        nombre: str,
        roles: tuple[str, ...],
        forzar_rol: str | None,
        id: str | None = None,
    ) -> bool:
        """Crea la cuenta si no existe; si existe, solo agrega `forzar_rol` si falta. Devuelve si la creó."""
        email_vo = Email.crear(email)
        validar_password(password)
        ahora = self.deps.clock.ahora()
        with self.deps.uow() as uow:
            existente = uow.usuarios.por_email(email_vo)
            if existente is None:
                usuario, evento = Usuario.registrar(
                    email=email_vo,
                    nombre=nombre,
                    password_hash=self.deps.hasher.hash(password),
                    ahora=ahora,
                    roles=roles,
                    id=id,
                    origen=ORIGEN_SISTEMA,
                )
                if uow.usuarios.agregar_si_no_existe(usuario):
                    uow.outbox.registrar(evento)
                    uow.commit()
                    return True
                existente = uow.usuarios.por_email(email_vo)  # otra réplica la creó a la vez
            if forzar_rol and existente is not None:
                cambios = existente.asignar_rol(Rol.crear(forzar_rol), por=SISTEMA, ahora=ahora)
                if forzar_rol in ROLES_EXCLUYENTES and CUSTOMER in existente.roles:
                    # una cuenta creada antes de los roles excluyentes: le falta quitar `customer`
                    cambios += existente.revocar_rol(Rol.crear(CUSTOMER), por=SISTEMA, ahora=ahora)
                aplicar_cambios_de_roles(uow, existente.id, cambios)
            uow.commit()
            return False


class AsegurarAdminInicial(_AsegurarUsuario):
    def __call__(self, *, email: str, password: str, nombre: str) -> bool:
        creado = self._asegurar(email=email, password=password, nombre=nombre, roles=(ADMIN,), forzar_rol=ADMIN)
        log.info("admin_inicial_asegurado", creado=creado)
        return creado


DEMO_PASSWORD = "demo1234"
# Ids fijos para que otros servicios puedan referir a los usuarios demo: la semilla de catalog
# asigna sus eventos demo a OWNER_DEMO_ID. Una base creada antes conserva el id que tenía.
OWNER_DEMO_ID = "00000000-0000-4000-8000-000000000101"
CLIENTE_DEMO_ID = "00000000-0000-4000-8000-000000000102"
USUARIOS_DEMO = (
    (OWNER_DEMO_ID, "owner@ticketera.local", "Organizador Demo", (EVENT_OWNER,)),
    (CLIENTE_DEMO_ID, "cliente@ticketera.local", "Cliente Demo", (CUSTOMER,)),
)


class AsegurarUsuariosDemo(_AsegurarUsuario):
    def __call__(self, *, activado: bool) -> int:
        """Crea los usuarios demo que falten. Devuelve cuántos creó."""
        if not activado:
            return 0
        creados = sum(
            self._asegurar(email=email, password=DEMO_PASSWORD, nombre=nombre, roles=roles, forzar_rol=None, id=id)
            for id, email, nombre, roles in USUARIOS_DEMO
        )
        log.info("usuarios_demo_asegurados", creados=creados)
        self._avisar_ids_distintos()
        return creados

    def _avisar_ids_distintos(self) -> None:
        """Una base anterior a los ids fijos conserva los suyos: lo deja en el log, sin cambiarlos."""
        with self.deps.uow() as uow:
            for id, email, _, _ in USUARIOS_DEMO:
                usuario = uow.usuarios.por_email(Email.crear(email))
                if usuario is not None and usuario.id != id:
                    log.warning("usuario_demo_con_id_distinto", email=email, esperado=id)


# --- Clientes de servicio ---------------------------------------------------------------------


class ConfiguracionCliente(Protocol):
    client_id: str
    secret: str
    roles: frozenset[str]


class SincronizarClientesDeServicio(_CasoDeUso):
    """Deja los clientes de servicio como dice la configuración. Idempotente y seguro con réplicas
    que arrancan a la vez (la sincronización queda bloqueada hasta el commit)."""

    def __call__(self, configurados: Iterable[ConfiguracionCliente]) -> dict[str, int]:
        configurados = list(configurados)
        ahora = self.deps.clock.ahora()
        resumen = {"creados": 0, "actualizados": 0, "desactivados": 0}
        with self.deps.uow() as uow:
            uow.clientes.bloquear_para_sincronizar()
            existentes = {c.client_id: c for c in uow.clientes.todos()}
            for conf in configurados:
                cliente = existentes.get(conf.client_id)
                if cliente is None:
                    nuevo = ClienteDeServicio.crear(
                        client_id=conf.client_id,
                        secret_hash=self.deps.hasher.hash(conf.secret),
                        roles=conf.roles,
                        ahora=ahora,
                    )
                    uow.clientes.guardar(nuevo)
                    resumen["creados"] += 1
                    continue
                mismo_secreto = self.deps.hasher.verify(cliente.secret_hash, conf.secret)
                secret_hash = None if mismo_secreto else self.deps.hasher.hash(conf.secret)
                if cliente.reconfigurar(roles=conf.roles, secret_hash=secret_hash, ahora=ahora):
                    uow.clientes.guardar(cliente)
                    resumen["actualizados"] += 1
            ids = {c.client_id for c in configurados}
            for client_id, cliente in existentes.items():
                if client_id not in ids and cliente.desactivar(ahora=ahora):
                    uow.clientes.guardar(cliente)
                    resumen["desactivados"] += 1
            uow.commit()
        log.info("clientes_de_servicio_sincronizados", **resumen)
        return resumen


class EmitirTokenDeServicio(_CasoDeUso):
    """Client credentials: rate limit antes de verificar y el mismo error para cliente inexistente,
    inactivo o secreto incorrecto (con un hash ficticio para igualar los tiempos)."""

    @cached_property
    def _hash_fijo(self) -> str:
        return self.deps.hasher.hash("secreto-inexistente-para-igualar-tiempos")

    def __call__(self, *, client_id: str, client_secret: str, ip: str) -> AccessToken:
        client_id = (client_id or "")[:CLIENT_ID_MAX]
        try:
            retry_after = self.deps.limiter.registrar_intento_cliente(ip, client_id)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")
            retry_after = None
        if retry_after is not None:
            log.warning("token_servicio_limitado", client_id=client_id)
            raise LimiteExcedido(retry_after)

        with self.deps.uow() as uow:
            cliente = uow.clientes.por_id(client_id) if CLIENT_ID.fullmatch(client_id) else None
        if cliente is None or not cliente.activo:
            self.deps.hasher.verify(self._hash_fijo, client_secret or "")
            valido = False
        else:
            valido = self.deps.hasher.verify(cliente.secret_hash, client_secret or "")
        if not valido:
            self._fallo(ip, client_id)
            raise ClienteInvalido()

        log.info("token_servicio_emitido", client_id=client_id)
        return self.deps.tokens.emitir_servicio(cliente.sub, cliente.roles)

    def _fallo(self, ip: str, client_id: str) -> None:
        log.info("token_servicio_rechazado", client_id=client_id, motivo="invalid_client")
        try:
            self.deps.limiter.registrar_fallo_cliente(ip, client_id)
        except LimitadorNoDisponible:
            log.warning("rate_limit_no_aplicado", motivo="limitador_no_disponible")


__all__ = [
    "EmitirTokenDeServicio",
    "SincronizarClientesDeServicio",
    "AsegurarAdminInicial",
    "AsegurarUsuariosDemo",
    "AsignarRol",
    "CerrarSesion",
    "ConsultarCuenta",
    "Dependencias",
    "DesactivarUsuario",
    "IniciarSesion",
    "ListarUsuarios",
    "ReactivarUsuario",
    "RegistrarCliente",
    "RenovarSesion",
    "RevocarRol",
]
