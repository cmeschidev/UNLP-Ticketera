"""Operaciones de aprovisionamiento sobre PostgreSQL.

Cada servicio tiene un rol y un schema con su mismo nombre. El rol es dueño del schema y su
`search_path` apunta solo a él, de modo que las tablas creadas sin schema explícito (incluida
la tabla de versiones de Alembic) quedan en el schema del servicio.
"""

import os
from collections.abc import Mapping
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from psycopg import sql

from ticketera_dbtools.names import validate_service_name

SERVICE_URL_SCHEME = "postgresql+psycopg"


def to_libpq_url(url: str) -> str:
    """Quita el driver de SQLAlchemy (`postgresql+psycopg://`) para usar la URL con psycopg."""
    scheme, sep, rest = url.partition("://")
    if not sep:
        raise ValueError(f"URL de base de datos inválida: {url!r}")
    return f"{scheme.split('+', 1)[0]}://{rest}"


def password_env_var(service: str) -> str:
    return f"{service.upper()}_DB_PASSWORD"


def resolve_password(
    service: str,
    explicit: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Contraseña del servicio: la explícita, la de `<SERVICIO>_DB_PASSWORD` o su nombre."""
    if explicit:
        return explicit
    env = os.environ if env is None else env
    return env.get(password_env_var(service)) or service


def build_database_url(admin_url: str, service: str, password: str) -> str:
    """`DATABASE_URL` del servicio: mismo host, puerto y base que la URL de administrador."""
    parts = urlsplit(to_libpq_url(admin_url))
    host = parts.hostname or "localhost"
    if ":" in host:  # IPv6
        host = f"[{host}]"
    netloc = f"{quote(service, safe='')}:{quote(password, safe='')}@{host}"
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((SERVICE_URL_SCHEME, netloc, parts.path, parts.query, ""))


def connect_admin(admin_url: str) -> psycopg.Connection:
    return psycopg.connect(to_libpq_url(admin_url), autocommit=True)


def role_exists(conn: psycopg.Connection, role: str) -> bool:
    return conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone() is not None


def provision(conn: psycopg.Connection, service: str, password: str | None = None) -> bool:
    """Crea (o completa) el rol y el schema del servicio. Es idempotente.

    `password` se usa al crear el rol; si el rol ya existe, solo se cambia cuando se pasa
    explícitamente. Si es `None` y el rol no existe, se usa `resolve_password(service)`.
    Devuelve True si el rol se creó en esta llamada.
    """
    validate_service_name(service)
    role = sql.Identifier(service)
    dbname = sql.Identifier(conn.info.dbname)

    with conn.transaction():
        created = not role_exists(conn, service)
        if created:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    role, sql.Literal(password or resolve_password(service))
                )
            )
        elif password:
            conn.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, sql.Literal(password))
            )

        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {0} AUTHORIZATION {0}").format(role))
        # Aislamiento explícito, independiente de los permisos por defecto de cada versión.
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(dbname))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(dbname, role))
        conn.execute(sql.SQL("ALTER ROLE {0} SET search_path = {0}").format(role))
    return created


def deprovision(conn: psycopg.Connection, service: str) -> bool:
    """Elimina el schema del servicio con todo su contenido y su rol.

    Devuelve False si el servicio no existía.
    """
    validate_service_name(service)
    role = sql.Identifier(service)
    with conn.transaction():
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(role))
        if not role_exists(conn, service):
            return False
        # Quita los privilegios otorgados al rol (p. ej. CONNECT) para poder eliminarlo.
        conn.execute(sql.SQL("DROP OWNED BY {}").format(role))
        conn.execute(sql.SQL("DROP ROLE {}").format(role))
    return True
