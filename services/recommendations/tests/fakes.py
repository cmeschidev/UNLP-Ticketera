"""Repositorios en memoria para los tests unitarios (misma semántica que los SQL)."""

from dataclasses import replace
from datetime import datetime

from recommendations.domain.errores import CatalogoNoDisponible, VentasNoDisponibles
from recommendations.domain.eventos import CompraHistorial, EventoCandidato, ResultadoCandidatos
from recommendations.domain.preferencias import Preferencia, Vista, minuto_de


class RelojFalso:
    def __init__(self, ahora: datetime) -> None:
        self._ahora = ahora

    def ahora(self) -> datetime:
        return self._ahora

    def fijar(self, ahora: datetime) -> None:
        self._ahora = ahora


class RepoPreferencias:
    def __init__(self) -> None:
        self.datos: dict[str, Preferencia] = {}

    def por_usuario(self, usuario_id: str) -> Preferencia | None:
        return self.datos.get(usuario_id)

    def guardar(self, preferencia: Preferencia, ahora: datetime) -> Preferencia:
        anterior = self.datos.get(preferencia.usuario_id)
        guardada = replace(
            preferencia,
            creada_en=anterior.creada_en if anterior and anterior.creada_en else ahora,
            actualizada_en=ahora,
        )
        self.datos[preferencia.usuario_id] = guardada
        return guardada


class RepoVistas:
    def __init__(self) -> None:
        self.datos: dict[tuple[str, str, datetime], Vista] = {}

    def registrar(self, vista: Vista) -> bool:
        clave = (vista.usuario_id, vista.evento_id, minuto_de(vista.vista_en))
        if clave in self.datos:
            return False
        self.datos[clave] = vista
        return True

    def recientes(self, usuario_id: str, desde: datetime) -> list[Vista]:
        return sorted(
            (v for v in self.datos.values() if v.usuario_id == usuario_id and v.vista_en >= desde),
            key=lambda v: (v.vista_en, v.evento_id),
            reverse=True,
        )

    def purgar_anteriores_a(self, corte: datetime) -> int:
        vencidas = [clave for clave, v in self.datos.items() if v.vista_en < corte]
        for clave in vencidas:
            del self.datos[clave]
        return len(vencidas)


class ProveedorFalso:
    """`ProveedorDeCandidatos` en memoria; con `falla=True` simula a catalog caído."""

    def __init__(self, eventos=(), *, falla: bool = False, parcial: bool = False) -> None:
        self.eventos = list(eventos)
        self.falla = falla
        self.parcial = parcial
        self.pedidos: list[tuple] = []

    async def obtener_eventos(self, desde, maximo, *, desde_futuro=None, provincia=None, ciudad=None):
        self.pedidos.append((desde, maximo, desde_futuro, provincia, ciudad))
        if self.falla:
            raise CatalogoNoDisponible("catalog caído (fake)")
        return ResultadoCandidatos(eventos=list(self.eventos), parcial=self.parcial)


class CacheFalsa:
    """`CacheDeDatos` en memoria con TTL por reloj inyectable (para probar expiración)."""

    def __init__(self) -> None:
        self.datos: dict[str, tuple[str, float]] = {}  # clave -> (valor, vence_en epoch)
        self.reloj_epoch = 1_000_000.0
        self.errores = 0
        self._conteos: dict[str, dict[str, int]] = {}
        self.borrados: list[str] = []

    def _contar(self, dato, acierto):
        cont = self._conteos.setdefault(dato, {"aciertos": 0, "fallos": 0})
        cont["aciertos" if acierto else "fallos"] += 1

    def avanzar(self, segundos: float) -> None:
        self.reloj_epoch += segundos

    def obtener(self, clave: str, dato: str):
        item = self.datos.get(clave)
        if item is None or item[1] <= self.reloj_epoch:
            self._contar(dato, False)
            return None
        self._contar(dato, True)
        return item[0]

    def guardar(self, clave: str, valor: str, ttl_segundos: int) -> None:
        self.datos[clave] = (valor, self.reloj_epoch + ttl_segundos)

    def borrar_con_patron(self, patron: str) -> None:
        self.borrados.append(patron)
        import fnmatch

        for clave in [k for k in self.datos if fnmatch.fnmatch(k, patron)]:
            del self.datos[clave]

    def estadisticas(self) -> dict:
        datos = {}
        for dato, cont in self._conteos.items():
            total = cont["aciertos"] + cont["fallos"]
            datos[dato] = {**cont, "tasa_aciertos": (cont["aciertos"] / total) if total else None}
        return {"habilitada": True, "errores": self.errores, "datos": datos}


class VentasFalsas:
    """`ClienteVentas` en memoria; con `falla=True` simula a sales caído."""

    def __init__(self, historial=(), vendidos=None, *, falla: bool = False) -> None:
        self._historial = list(historial)
        self._vendidos = dict(vendidos or {})
        self.falla = falla
        self.pedidos_historial: list[str] = []

    async def historial(self, usuario_id: str) -> list[CompraHistorial]:
        self.pedidos_historial.append(usuario_id)
        if self.falla:
            raise VentasNoDisponibles("sales caído (fake)")
        return list(self._historial)

    async def vendidos_por_evento(self) -> dict[str, int]:
        if self.falla:
            raise VentasNoDisponibles("sales caído (fake)")
        return dict(self._vendidos)


def evento_fake(
    id: str,
    *,
    nombre: str | None = None,
    inicio: datetime,
    inicio_venta: datetime,
    lugar: str = "Teatro",
    ciudad: str | None = "La Plata",
    provincia: str | None = "Buenos Aires",
    tipo: str | None = "jazz",
    owner_id: str = "o-1",
) -> EventoCandidato:
    return EventoCandidato(
        id=id,
        nombre=nombre or f"Evento {id}",
        inicio=inicio,
        inicio_venta=inicio_venta,
        lugar=lugar,
        ciudad=ciudad,
        provincia=provincia,
        tipo=tipo,
        owner_id=owner_id,
        precio_desde="100.00",
        imagen_tile=None,
    )
