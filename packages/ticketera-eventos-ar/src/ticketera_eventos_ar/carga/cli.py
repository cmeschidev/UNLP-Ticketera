"""Comando `cargar-eventos`: carga eventos del dataset en un entorno por las APIs de identity y catalog."""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import secrets
import sys
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ticketera_eventos_ar.carga.clientes import ErrorServicio
from ticketera_eventos_ar.carga.orquestador import Resultado, Servicios, cargar
from ticketera_eventos_ar.carga.plan import planificar
from ticketera_eventos_ar.carga.registro import ESTADO_POR_DEFECTO, CorridaEnUso, Lock, Registro
from ticketera_eventos_ar.ensamblado import SQLITE
from ticketera_eventos_ar.lectura import abrir

OK, CON_FALLAS, OPCIONES_INVALIDAS, NO_SE_PUDO_EMPEZAR = 0, 1, 2, 3
CORRIDA_VALIDA = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def _env(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre, defecto)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cargar-eventos",
        description="Carga eventos del dataset en un entorno de tiketeAR por las APIs de identity y catalog.",
    )
    cuantos = p.add_mutually_exclusive_group(required=True)
    cuantos.add_argument("--eventos", type=int, metavar="N", help="cantidad de eventos a cargar")
    cuantos.add_argument("--todos", action="store_true", help="cargar todos los eventos del dataset")
    p.add_argument("--dataset", type=Path, default=SQLITE, help="SQLite del dataset (por defecto, el versionado)")
    p.add_argument("--semilla", type=int, help="semilla del subconjunto y los borradores (por defecto, la del dataset)")
    p.add_argument("--borradores", type=float, default=5, help="porcentaje de eventos que quedan en borrador (5)")
    p.add_argument("--estacionalidad", action="store_true", help="correr fechas en años de 364 días y conservar el mes")
    p.add_argument("--factor-precios", default="1", help="multiplicador de precios (1)")
    p.add_argument("--tope-numerados", type=int, metavar="N", help="máximo de asientos numerados por evento")
    p.add_argument("--concurrencia", type=int, default=1, help="eventos en paralelo (1: catalog rinde más en serie)")
    p.add_argument("--corrida", help="id de la corrida, para reanudarla (se genera si se omite)")
    p.add_argument(
        "--estado", type=Path, default=ESTADO_POR_DEFECTO, help=f"directorio del registro ({ESTADO_POR_DEFECTO})"
    )
    p.add_argument("--forzar", action="store_true", help="liberar el lock de una corrida cuyo proceso ya no existe")
    p.add_argument("--identity-url", default=_env("TICKETERA_IDENTITY_URL", "http://localhost:8001"))
    p.add_argument("--catalog-url", default=_env("TICKETERA_CATALOG_URL", "http://localhost:8002"))
    p.add_argument("--admin-email", default=_env("TICKETERA_ADMIN_EMAIL", "admin@ticketera.local"))
    p.add_argument(
        "--admin-password",
        default=_env("TICKETERA_ADMIN_PASSWORD", "admin1234"),
        help="también TICKETERA_ADMIN_PASSWORD",
    )
    return p


def _validar(p: argparse.ArgumentParser, a: argparse.Namespace) -> Decimal:
    if a.eventos is not None and a.eventos < 1:
        p.error("--eventos debe ser al menos 1")
    if not 0 <= a.borradores <= 100:
        p.error("--borradores debe estar entre 0 y 100")
    try:
        factor = Decimal(a.factor_precios)
    except InvalidOperation:
        p.error("--factor-precios debe ser un número")
    if not factor.is_finite() or factor <= 0:
        p.error("--factor-precios debe ser mayor que 0")
    if a.tope_numerados is not None and a.tope_numerados < 10:
        p.error("--tope-numerados debe ser al menos 10 (una fila)")
    if a.concurrencia < 1:
        p.error("--concurrencia debe ser al menos 1")
    if a.corrida is not None and not CORRIDA_VALIDA.match(a.corrida):
        p.error("--corrida admite minúsculas, números y guiones (hasta 40)")
    if not a.dataset.is_file():
        p.error(f"--dataset: no existe {a.dataset}")
    return factor


def nueva_corrida(ahora: datetime) -> str:
    return f"{ahora:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def resumen(r: Resultado, ruta: Path) -> str:
    lineas = [
        f"publicados: {r.publicados}",
        f"borradores: {r.borradores}",
        f"fallidos: {len(r.fallidos)}",
        f"salteados: {r.salteados}",
        f"owners creados: {r.owners_creados}",
        f"duración: {r.duracion:.1f} s",
        f"registro: {ruta}",
    ]
    lineas += [f"  fallido {e}: {m}" for e, m in sorted(r.fallidos.items())]
    return "\n".join(lineas)


def main(argv: list[str] | None = None, *, servicios: Servicios | None = None, ahora: datetime | None = None) -> int:
    parser = _parser()
    a = parser.parse_args(argv)
    factor = _validar(parser, a)
    ahora = ahora or datetime.now(UTC)
    corrida = a.corrida or nueva_corrida(ahora)

    with abrir(a.dataset) as lector:
        eventos = lector.eventos()
        semilla = a.semilla if a.semilla is not None else lector.metadatos().semilla
    plan = planificar(
        eventos,
        ahora=ahora,
        cantidad=None if a.todos else a.eventos,
        semilla=semilla,
        borradores=a.borradores,
        estacionalidad=a.estacionalidad,
        factor_precios=factor,
        tope_numerados=a.tope_numerados,
    )
    servicios = servicios or Servicios(a.identity_url, a.catalog_url, a.admin_email, a.admin_password)
    try:
        with Lock(a.estado, corrida, forzar=a.forzar):
            registro = Registro(a.estado, corrida)
            registro.guardar_opciones(
                {
                    "eventos": None if a.todos else a.eventos,
                    "semilla": semilla,
                    "borradores": a.borradores,
                    "estacionalidad": a.estacionalidad,
                    "factor_precios": str(factor),
                    "tope_numerados": a.tope_numerados,
                    "dataset": str(a.dataset),
                    "corrimiento_dias": plan.corrimiento_dias,
                }
            )
            print(f"corrida {corrida}: {len(plan.eventos)} eventos, corrimiento de {plan.corrimiento_dias} días")
            resultado = asyncio.run(cargar(plan, registro, servicios, concurrencia=a.concurrencia))
    except CorridaEnUso as exc:
        print(f"error: {exc}", file=sys.stderr)
        return NO_SE_PUDO_EMPEZAR
    except ErrorServicio as exc:
        print(f"error: no se pudo iniciar la carga: {exc.motivo}", file=sys.stderr)
        return NO_SE_PUDO_EMPEZAR
    print(resumen(resultado, registro.ruta))
    return OK if resultado.ok else CON_FALLAS


if __name__ == "__main__":
    sys.exit(main())
