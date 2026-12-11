"""Orquestador async de la carga: owners por productora, creación y publicación concurrente, reanudación."""

from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass, field

import httpx

from ticketera_eventos_ar.carga.adaptador import adaptar
from ticketera_eventos_ar.carga.clientes import (
    Catalog,
    Dormir,
    ErrorServicio,
    Identity,
    Limitador,
    Reloj,
    Sesion,
)
from ticketera_eventos_ar.carga.plan import EventoPlanificado, Plan
from ticketera_eventos_ar.carga.registro import BORRADOR, CREADO, FALLIDO, PUBLICADO, TERMINADOS, Registro

DOMINIO_OWNERS = "ticketera.local"


def email_owner(slug: str, corrida: str) -> str:
    return f"productora-{slug}+{corrida}@{DOMINIO_OWNERS}"


@dataclass
class Resultado:
    publicados: int = 0
    borradores: int = 0
    salteados: int = 0
    owners_creados: int = 0
    fallidos: dict[str, str] = field(default_factory=dict)  # evento → motivo
    duracion: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.fallidos


@dataclass
class Servicios:
    identity_url: str
    catalog_url: str
    admin_email: str
    admin_password: str
    transporte: httpx.AsyncBaseTransport | None = None
    dormir: Dormir = asyncio.sleep
    reloj: Reloj = time.monotonic


async def cargar(plan: Plan, registro: Registro, servicios: Servicios, *, concurrencia: int = 1) -> Resultado:
    """Carga el plan según el registro. Lanza `CredencialesInvalidas` si el admin no puede entrar."""
    inicio = servicios.reloj()
    resultado = Resultado()
    pendientes: list[EventoPlanificado] = []
    for p in plan.eventos:
        if registro.evento(p.evento.id).get("estado") in TERMINADOS:
            resultado.salteados += 1
        else:
            pendientes.append(p)
    if not pendientes:
        resultado.duracion = servicios.reloj() - inicio
        return resultado

    limitador = Limitador(reloj=servicios.reloj, dormir=servicios.dormir)
    sesiones: list[Sesion] = []

    def sesion(email: str, password: str) -> Sesion:
        s = Sesion(
            servicios.identity_url, email, password, limitador, transporte=servicios.transporte, dormir=servicios.dormir
        )
        sesiones.append(s)
        return s

    catalog = Catalog(servicios.catalog_url, transporte=servicios.transporte)
    try:
        owners, fallas = await _preparar_owners(pendientes, registro, servicios, sesion, resultado)
        semaforo = asyncio.Semaphore(concurrencia)

        async def uno(p: EventoPlanificado) -> None:
            async with semaforo:
                await _cargar_evento(p, registro, catalog, owners, fallas, resultado)

        await asyncio.gather(*(uno(p) for p in pendientes))
    finally:
        await catalog.cerrar()
        for s in sesiones:
            await s.cerrar()
    resultado.duracion = servicios.reloj() - inicio
    return resultado


async def _preparar_owners(pendientes, registro: Registro, servicios: Servicios, sesion, resultado: Resultado):
    """Crea (o reutiliza) un owner por productora, en secuencia. Devuelve sesiones y fallas por productora."""
    productoras = {p.evento.productora.id: p.evento.productora for p in pendientes}
    owners: dict[str, Sesion] = {}
    fallas: dict[str, str] = {}
    faltan = [slug for slug in sorted(productoras) if not registro.owners.get(slug, {}).get("rol")]
    identity = None
    if faltan:
        admin = sesion(servicios.admin_email, servicios.admin_password)
        await admin.login()  # CredencialesInvalidas o ErrorServicio cortan la corrida sin crear nada
        identity = Identity(admin)
    for slug in sorted(productoras):
        try:
            datos = registro.owners.get(slug)
            if datos is None:
                email = email_owner(slug, registro.corrida)
                password = secrets.token_urlsafe(18)
                user_id = await identity.registrar(email, productoras[slug].nombre, password)
                registro.guardar_owner(slug, user_id, email, password)
                datos = registro.owners[slug]
                resultado.owners_creados += 1
            if not datos.get("rol"):
                await identity.hacer_owner(datos["user_id"])
                datos["rol"] = True
                registro.guardar()
            owner = sesion(datos["email"], datos["password"])
            await owner.login()
            owners[slug] = owner
        except ErrorServicio as exc:
            fallas[slug] = exc.motivo
    return owners, fallas


async def _cargar_evento(
    p: EventoPlanificado, registro: Registro, catalog: Catalog, owners, fallas, resultado: Resultado
) -> None:
    ev = p.evento
    slug = ev.productora.id
    if slug in fallas:
        motivo = f"owner de {slug}: {fallas[slug]}"
        registro.marcar(ev.id, FALLIDO, owner=slug, motivo=motivo)
        resultado.fallidos[ev.id] = motivo
        return
    owner = owners[slug]
    # Un evento creado (o que falló al publicarse) ya existe en catalog: se publica sin crearlo de nuevo.
    catalog_id = registro.evento(ev.id).get("catalog_id")
    try:
        if catalog_id is None:
            catalog_id = await catalog.crear(owner, adaptar(ev))
            registro.marcar(ev.id, CREADO, owner=slug, catalog_id=catalog_id)
        if p.borrador:
            registro.marcar(ev.id, BORRADOR, owner=slug, catalog_id=catalog_id)
            resultado.borradores += 1
        else:
            await catalog.publicar(owner, catalog_id)
            registro.marcar(ev.id, PUBLICADO, owner=slug, catalog_id=catalog_id)
            resultado.publicados += 1
    except ErrorServicio as exc:
        registro.marcar(ev.id, FALLIDO, owner=slug, catalog_id=catalog_id, motivo=exc.motivo)
        resultado.fallidos[ev.id] = exc.motivo
