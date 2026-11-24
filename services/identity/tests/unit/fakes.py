"""Implementaciones en memoria de los puertos y repositorios, para los tests unitarios."""

import copy
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from identity.application.ports import AccessToken, LimitadorNoDisponible
from identity.application.use_cases import Dependencias
from identity.domain.cliente_servicio import ClienteDeServicio
from identity.domain.events import EventoDominio
from identity.domain.repositories import EmailDuplicado, FiltroSolicitudes, FiltroUsuarios
from identity.domain.sesion import RefreshToken, SesionRefresh
from identity.domain.solicitud_rol import EstadoSolicitud, SolicitudRol
from identity.domain.usuario import Usuario
from identity.domain.values import Email


class FakeClock:
    def __init__(self, ahora: datetime = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)) -> None:
        self.now = ahora

    def ahora(self) -> datetime:
        return self.now

    def avanzar(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


class FakeHasher:
    def __init__(self) -> None:
        self.verificaciones: list[str] = []

    def hash(self, password: str) -> str:
        return "fake$" + hashlib.sha256(password.encode()).hexdigest()

    def verify(self, password_hash: str, password: str) -> bool:
        self.verificaciones.append(password_hash)
        return password_hash == self.hash(password)


class FakeTokens:
    def emitir(self, usuario_id: str, roles) -> AccessToken:
        return AccessToken(f"access:{usuario_id}:{','.join(sorted(roles))}", 900)

    def emitir_servicio(self, sub: str, roles) -> AccessToken:
        return AccessToken(f"service:{sub}:{','.join(sorted(roles))}", 300)


class FakeLimiter:
    """Mismas reglas que el limitador de Redis (30 por IP, 5 fallos por email), sin vencimiento."""

    def __init__(self, limite_ip: int = 30, limite_email: int = 5) -> None:
        self.limite_ip = limite_ip
        self.limite_email = limite_email
        self.por_ip: dict[str, int] = {}
        self.fallos: dict[str, int] = {}
        self.limite_cliente = 10
        self.fallos_cliente: dict[tuple[str, str], int] = {}
        self.caido = False

    def registrar_intento(self, ip: str, email: str) -> int | None:
        if self.caido:
            raise LimitadorNoDisponible()
        self.por_ip[ip] = self.por_ip.get(ip, 0) + 1
        if self.por_ip[ip] > self.limite_ip:
            return 60
        if self.fallos.get(email, 0) >= self.limite_email:
            return 900
        return None

    def registrar_fallo(self, email: str) -> None:
        if self.caido:
            raise LimitadorNoDisponible()
        self.fallos[email] = self.fallos.get(email, 0) + 1

    def registrar_intento_cliente(self, ip: str, client_id: str) -> int | None:
        if self.caido:
            raise LimitadorNoDisponible()
        if self.fallos_cliente.get((client_id, ip), 0) >= self.limite_cliente:
            return 300
        return None

    def registrar_fallo_cliente(self, ip: str, client_id: str) -> None:
        if self.caido:
            raise LimitadorNoDisponible()
        self.fallos_cliente[(client_id, ip)] = self.fallos_cliente.get((client_id, ip), 0) + 1

    def vencer(self) -> None:
        self.por_ip.clear()
        self.fallos.clear()
        self.fallos_cliente.clear()


@dataclass
class Store:
    usuarios: dict[str, Usuario] = field(default_factory=dict)
    sesiones: dict[str, SesionRefresh] = field(default_factory=dict)
    tokens: dict[str, RefreshToken] = field(default_factory=dict)  # por hash
    outbox: list[EventoDominio] = field(default_factory=list)
    clientes: dict[str, ClienteDeServicio] = field(default_factory=dict)
    solicitudes: dict[str, SolicitudRol] = field(default_factory=dict)


class _Usuarios:
    def __init__(self, store: Store) -> None:
        self.s = store

    def agregar(self, usuario: Usuario) -> None:
        if not self.agregar_si_no_existe(usuario):
            raise EmailDuplicado()

    def agregar_si_no_existe(self, usuario: Usuario) -> bool:
        if any(u.email == usuario.email for u in self.s.usuarios.values()):
            return False
        self.s.usuarios[usuario.id] = copy.deepcopy(usuario)
        return True

    def por_id(self, usuario_id: str) -> Usuario | None:
        u = self.s.usuarios.get(usuario_id)
        return copy.deepcopy(u) if u else None

    def por_id_bloqueado(self, usuario_id: str) -> Usuario | None:
        return self.por_id(usuario_id)

    def por_ids(self, usuario_ids) -> list[Usuario]:
        return [self.por_id(i) for i in set(usuario_ids) if i in self.s.usuarios]

    def por_email(self, email: Email) -> Usuario | None:
        return next((copy.deepcopy(u) for u in self.s.usuarios.values() if u.email == email), None)

    def listar(self, filtro: FiltroUsuarios):
        items = sorted(self.s.usuarios.values(), key=lambda u: (u.creado_en, u.id))
        if filtro.email:
            items = [u for u in items if filtro.email in u.email.valor]
        if filtro.rol:
            items = [u for u in items if filtro.rol in u.roles]
        start = (filtro.page - 1) * filtro.size
        return [copy.deepcopy(u) for u in items[start : start + filtro.size]], len(items)

    def agregar_rol(self, usuario_id: str, rol: str) -> bool:
        roles = self.s.usuarios[usuario_id].roles
        if rol in roles:
            return False
        roles.add(rol)
        return True

    def quitar_rol(self, usuario_id: str, rol: str) -> bool:
        roles = self.s.usuarios[usuario_id].roles
        if rol not in roles:
            return False
        roles.discard(rol)
        return True

    def cambiar_activo(self, usuario_id: str, activo: bool) -> bool:
        u = self.s.usuarios[usuario_id]
        if u.activo == activo:
            return False
        u.activo = activo
        return True


class _Sesiones:
    def __init__(self, store: Store) -> None:
        self.s = store

    def agregar(self, sesion: SesionRefresh, token: RefreshToken) -> None:
        self.s.sesiones[sesion.id] = copy.deepcopy(sesion)
        self.s.tokens[token.token_hash] = copy.deepcopy(token)

    def token_para_renovar(self, token_hash: str):
        token = self.s.tokens.get(token_hash)
        if token is None:
            return None
        return copy.deepcopy(self.s.sesiones[token.sesion_id]), copy.deepcopy(token)

    def guardar_renovacion(self, sesion, token, nuevo) -> None:
        self.s.sesiones[sesion.id] = copy.deepcopy(sesion)
        self.s.tokens[token.token_hash] = copy.deepcopy(token)
        if nuevo is not None:
            self.s.tokens[nuevo.token_hash] = copy.deepcopy(nuevo)

    def revocar_por_token(self, token_hash: str, ahora: datetime) -> bool:
        token = self.s.tokens.get(token_hash)
        return token is not None and self.s.sesiones[token.sesion_id].revocar(ahora)

    def revocar_de_usuario(self, usuario_id: str, ahora: datetime) -> int:
        return sum(s.revocar(ahora) for s in self.s.sesiones.values() if s.usuario_id == usuario_id)

    def borrar_vencidos(self, antes_de: datetime) -> int:
        vencidos = [h for h, t in self.s.tokens.items() if t.vence_en < antes_de]
        for h in vencidos:
            del self.s.tokens[h]
        return len(vencidos)


class _Clientes:
    def __init__(self, store: Store) -> None:
        self.s = store

    def bloquear_para_sincronizar(self) -> None:
        pass

    def por_id(self, client_id: str) -> ClienteDeServicio | None:
        c = self.s.clientes.get(client_id)
        return copy.deepcopy(c) if c else None

    def todos(self) -> list[ClienteDeServicio]:
        return [copy.deepcopy(c) for c in sorted(self.s.clientes.values(), key=lambda c: c.client_id)]

    def guardar(self, cliente: ClienteDeServicio) -> None:
        self.s.clientes[cliente.client_id] = copy.deepcopy(cliente)


class _Solicitudes:
    def __init__(self, store: Store) -> None:
        self.s = store

    def _todas(self) -> list[SolicitudRol]:
        items = sorted(self.s.solicitudes.values(), key=lambda s: (s.creada_en, s.id))
        return [copy.deepcopy(s) for s in items]

    def agregar(self, solicitud: SolicitudRol) -> bool:
        if self.pendiente(solicitud.usuario_id, solicitud.rol) is not None:
            return False
        self.s.solicitudes[solicitud.id] = copy.deepcopy(solicitud)
        return True

    def usuario_de(self, solicitud_id: str) -> str | None:
        s = self.s.solicitudes.get(solicitud_id)
        return s.usuario_id if s else None

    def por_id(self, solicitud_id: str) -> SolicitudRol | None:
        return next((s for s in self._todas() if s.id == solicitud_id), None)

    def pendiente(self, usuario_id: str, rol: str) -> SolicitudRol | None:
        return next((s for s in self.pendientes_de(usuario_id) if s.rol == rol), None)

    def pendientes_de(self, usuario_id: str) -> list[SolicitudRol]:
        return [s for s in self._todas() if s.usuario_id == usuario_id and s.pendiente]

    def guardar(self, solicitud: SolicitudRol) -> None:
        self.s.solicitudes[solicitud.id] = copy.deepcopy(solicitud)

    def listar(self, filtro: FiltroSolicitudes):
        items = [
            s
            for s in self._todas()
            if (not filtro.servicio or s.servicio == filtro.servicio)
            and (not filtro.estado or s.estado is filtro.estado)
            and (not filtro.rol or s.rol == filtro.rol)
            and (not filtro.usuario_id or s.usuario_id == filtro.usuario_id)
        ]
        if filtro.estado is not EstadoSolicitud.PENDIENTE:
            items.reverse()
        start = (filtro.page - 1) * filtro.size
        return items[start : start + filtro.size], len(items)

    def contar_pendientes(self) -> int:
        return sum(s.pendiente for s in self.s.solicitudes.values())


class _Outbox:
    def __init__(self, store: Store) -> None:
        self.s = store

    def registrar(self, evento: EventoDominio) -> None:
        self.s.outbox.append(evento)


class FakeUnitOfWork:
    """Trabaja sobre una copia del store y la confirma solo con `commit()`."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def __enter__(self):
        self._work = copy.deepcopy(self._store)
        self.usuarios = _Usuarios(self._work)
        self.sesiones = _Sesiones(self._work)
        self.clientes = _Clientes(self._work)
        self.solicitudes = _Solicitudes(self._work)
        self.outbox = _Outbox(self._work)
        return self

    def __exit__(self, *exc) -> None:
        pass

    def commit(self) -> None:
        self._store.__dict__.update(copy.deepcopy(self._work).__dict__)


@dataclass
class Entorno:
    store: Store
    clock: FakeClock
    hasher: FakeHasher
    limiter: FakeLimiter
    deps: Dependencias

    def eventos(self, tipo: str | None = None) -> list[EventoDominio]:
        return [e for e in self.store.outbox if tipo is None or e.event_type == tipo]


def crear_entorno() -> Entorno:
    store, clock, hasher, limiter = Store(), FakeClock(), FakeHasher(), FakeLimiter()
    deps = Dependencias(
        uow=lambda: FakeUnitOfWork(store),
        hasher=hasher,
        tokens=FakeTokens(),
        limiter=limiter,
        clock=clock,
        roles_administrados={"catalog": frozenset({"event_owner"}), "payments": frozenset({"payments:operador"})},
        origenes_permitidos=frozenset({"http://localhost:3002"}),
    )
    return Entorno(store, clock, hasher, limiter, deps)
