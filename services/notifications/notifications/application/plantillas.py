"""Casos de uso de plantillas (los usan la API `/api/v1/plantillas` y el editor `/plantillas`, solo admin).

| Caso | Qué hace |
|---|---|
| `ListarPlantillas` / `VerPlantilla` | consulta |
| `CrearPlantilla` | alta en la versión 1 (409 si el nombre existe) |
| `ModificarPlantilla` | reemplazo con control de versión (409 si cambió); protege lo que usan las reglas |
| `DesactivarPlantilla` | baja lógica (409 si es del sistema y la piden otros servicios por envío directo) |
| `VistaPrevia` / `PrevisualizarBorrador` | renderiza sin encolar ni enviar |
"""

from dataclasses import dataclass, replace
from typing import Any

from notifications.application.casos import Dependencias
from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.domain.canales import Canal
from notifications.domain.errores import ErrorDeCampo, PlantillaInvalida
from notifications.domain.eventos import usos_de
from notifications.domain.plantillas import (
    MensajeRenderizado,
    Plantilla,
    Variable,
    VarianteEmail,
    VarianteSms,
    se_puede_desactivar,
)
from notifications.domain.puertos import FiltroPlantillas, PlantillaDuplicada, VersionDesactualizada
from notifications.domain.renderizado import renderizar
from ticketera_logging import get_logger

log = get_logger("notifications.plantillas")


@dataclass(frozen=True)
class BorradorPlantilla:
    """Lo que el admin escribe de una plantilla (todo menos el nombre, la versión y las marcas)."""

    descripcion: str = ""
    variables: tuple[Variable, ...] = ()
    email: VarianteEmail | None = None
    sms: VarianteSms | None = None
    activa: bool = True


def _validar(p: Plantilla) -> None:
    try:
        p.validar()
    except PlantillaInvalida as exc:
        raise DatosInvalidos(str(exc), exc.errores) from exc


def _no_desactivable(nombre: str) -> Conflicto:
    return Conflicto(f"La plantilla '{nombre}' es del sistema y la piden otros servicios: no se puede desactivar")


def _verificar_reglas(p: Plantilla) -> None:
    """Una plantilla del sistema conserva la variante y las variables que usan sus reglas (aunque esté
    inactiva), y solo se desactiva si no la piden otros servicios por envío directo."""
    if not p.sistema:
        return
    if not p.activa and not se_puede_desactivar(p):
        raise _no_desactivable(p.nombre)
    for uso in usos_de(p.nombre):
        if not p.tiene_canal(uso.canal):
            raise Conflicto(
                f"La plantilla '{p.nombre}' necesita la variante {uso.canal.value}: la usa una regla de eventos"
            )
        faltan = sorted(uso.variables - p.nombres)
        if faltan:
            raise Conflicto(
                f"La plantilla '{p.nombre}' necesita las variables {', '.join(faltan)}: las usa una regla de eventos"
            )


class _Caso:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps


class ListarPlantillas(_Caso):
    def __call__(self, filtro: FiltroPlantillas | None = None) -> list[Plantilla]:
        with self.deps.uow() as uow:
            return uow.plantillas.listar(filtro or FiltroPlantillas())


class VerPlantilla(_Caso):
    def __call__(self, nombre: str) -> Plantilla:
        with self.deps.uow() as uow:
            p = uow.plantillas.por_nombre(nombre)
        if p is None:
            raise NoEncontrado(f"No existe la plantilla {nombre}")
        return p


class CrearPlantilla(_Caso):
    def __call__(self, nombre: str, borrador: BorradorPlantilla, actor: str | None) -> Plantilla:
        ahora = self.deps.reloj.ahora()
        p = Plantilla(
            nombre=(nombre or "").strip(),
            descripcion=borrador.descripcion,
            variables=borrador.variables,
            email=borrador.email,
            sms=borrador.sms,
            activa=borrador.activa,
            version=1,
            actualizada_en=ahora,
            actualizada_por=actor,
            creada_en=ahora,
        )
        _validar(p)
        try:
            with self.deps.uow() as uow:
                uow.plantillas.agregar(p)
        except PlantillaDuplicada as exc:
            raise Conflicto(f"Ya existe una plantilla llamada {p.nombre}") from exc
        log.info("plantilla_creada", plantilla=p.nombre, actor=actor)
        return p


class ModificarPlantilla(_Caso):
    def __call__(self, nombre: str, version: int, borrador: BorradorPlantilla, actor: str | None) -> Plantilla:
        with self.deps.uow() as uow:
            actual = uow.plantillas.por_nombre(nombre)
            if actual is None:
                raise NoEncontrado(f"No existe la plantilla {nombre}")
            if actual.version != version:
                raise Conflicto(f"La plantilla {nombre} cambió mientras la editabas (versión actual {actual.version})")
            nueva = actual.con_cambios(
                descripcion=borrador.descripcion,
                variables=borrador.variables,
                email=borrador.email,
                sms=borrador.sms,
                activa=borrador.activa,
                ahora=self.deps.reloj.ahora(),
                actor=actor,
            )
            _validar(nueva)
            _verificar_reglas(nueva)
            try:
                uow.plantillas.actualizar(nueva, version)
            except VersionDesactualizada as exc:
                raise Conflicto(f"La plantilla {nombre} cambió mientras la editabas") from exc
        log.info("plantilla_modificada", plantilla=nombre, version=nueva.version, actor=actor)
        return nueva


class DesactivarPlantilla(_Caso):
    def __call__(self, nombre: str, actor: str | None) -> None:
        with self.deps.uow() as uow:
            actual = uow.plantillas.por_nombre(nombre)
            if actual is None:
                raise NoEncontrado(f"No existe la plantilla {nombre}")
            if not se_puede_desactivar(actual):
                raise _no_desactivable(nombre)
            if not actual.activa:
                return
            nueva = actual.con_cambios(
                descripcion=actual.descripcion,
                variables=actual.variables,
                email=actual.email,
                sms=actual.sms,
                activa=False,
                ahora=self.deps.reloj.ahora(),
                actor=actor,
            )
            try:
                uow.plantillas.actualizar(nueva, actual.version)
            except VersionDesactualizada as exc:
                raise Conflicto(f"La plantilla {nombre} cambió mientras la desactivabas") from exc
        log.info("plantilla_desactivada", plantilla=nombre, actor=actor)


def _previsualizar(p: Plantilla, canal: Canal, parametros: dict[str, Any]) -> MensajeRenderizado:
    try:
        return renderizar(replace(p, activa=True), canal, parametros)
    except PlantillaInvalida as exc:
        raise DatosInvalidos(str(exc), exc.errores) from exc


class VistaPrevia(_Caso):
    """La plantilla guardada renderizada con parámetros de ejemplo (también si está inactiva)."""

    def __call__(self, nombre: str, canal: Canal, parametros: dict[str, Any]) -> MensajeRenderizado:
        return _previsualizar(VerPlantilla(self.deps)(nombre), canal, parametros)


class PrevisualizarBorrador(_Caso):
    """Lo que el admin está editando, renderizado sin guardarlo (vista previa del editor)."""

    def __call__(
        self, nombre: str, borrador: BorradorPlantilla, canal: Canal, parametros: dict[str, Any]
    ) -> MensajeRenderizado:
        p = Plantilla(
            nombre=(nombre or "borrador").strip() or "borrador",
            descripcion=borrador.descripcion,
            variables=borrador.variables,
            email=borrador.email,
            sms=borrador.sms,
        )
        try:
            p.validar()
        except PlantillaInvalida as exc:
            errores = [e for e in exc.errores if e.campo != "nombre"]
            if errores:
                raise DatosInvalidos(str(exc), errores) from exc
        if not p.tiene_canal(canal):
            raise DatosInvalidos(
                f"El borrador no tiene variante {canal.value}",
                [ErrorDeCampo("canal", f"El borrador no tiene variante {canal.value}")],
            )
        return _previsualizar(p, canal, parametros)
