"""Comando `ticketera-db`.

Códigos de salida: 0 éxito, 1 error de base de datos, 2 uso o datos de entrada inválidos.
"""

import argparse
import os
import sys
from collections.abc import Sequence

import psycopg

from ticketera_dbtools.names import InvalidServiceName, parse_services, validate_service_name
from ticketera_dbtools.provision import (
    build_database_url,
    connect_admin,
    deprovision,
    provision,
    resolve_password,
)

EXIT_OK = 0
EXIT_DB_ERROR = 1
EXIT_USAGE = 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ticketera-db",
        description="Aprovisiona un usuario y un schema PostgreSQL aislados por microservicio.",
    )
    parser.add_argument(
        "--admin-url",
        default=os.environ.get("POSTGRES_ADMIN_URL"),
        help="URL de administrador (por defecto, la variable POSTGRES_ADMIN_URL)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("provision", help="crea el usuario y el schema de un servicio")
    p.add_argument("service")
    p.add_argument("--password", help="contraseña del usuario (por defecto <SERVICIO>_DB_PASSWORD o el nombre)")

    sub.add_parser("provision-all", help="aprovisiona cada servicio de la variable SERVICES")

    d = sub.add_parser("deprovision", help="elimina el schema (con su contenido) y el usuario de un servicio")
    d.add_argument("service")
    d.add_argument("--yes", action="store_true", help="confirma la eliminación")

    u = sub.add_parser("url", help="imprime el DATABASE_URL de un servicio sin modificar nada")
    u.add_argument("service")
    u.add_argument("--password")
    return parser


def _err(message: str) -> None:
    print(f"ticketera-db: {message}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    try:
        if args.command == "provision-all":
            services = parse_services(os.environ.get("SERVICES"))
        else:
            services = [validate_service_name(args.service)]
    except InvalidServiceName as exc:
        _err(str(exc))
        return EXIT_USAGE

    if args.command == "deprovision" and not args.yes:
        _err(f"deprovision elimina el schema {services[0]!r} con todos sus datos; confirmá con --yes")
        return EXIT_USAGE

    if not args.admin_url:
        _err("falta la URL de administrador: definí POSTGRES_ADMIN_URL o usá --admin-url")
        return EXIT_USAGE

    if args.command == "url":
        service = services[0]
        print(build_database_url(args.admin_url, service, resolve_password(service, args.password)))
        return EXIT_OK

    if args.command == "provision-all" and not services:
        print("SERVICES está vacío: no hay servicios para aprovisionar")
        return EXIT_OK

    try:
        with connect_admin(args.admin_url) as conn:
            if args.command == "deprovision":
                existed = deprovision(conn, services[0])
                print(f"{services[0]}: {'eliminado' if existed else 'no existía'}")
                return EXIT_OK

            explicit = getattr(args, "password", None)
            for service in services:
                created = provision(conn, service, explicit)
                url = build_database_url(args.admin_url, service, resolve_password(service, explicit))
                print(f"{service}: {'creado' if created else 'ya existía'}")
                print(f"DATABASE_URL={url}")
    except psycopg.Error as exc:
        _err(f"error de base de datos: {exc}")
        return EXIT_DB_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
