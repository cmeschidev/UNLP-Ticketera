"""Implementaciones en memoria de los puertos del catálogo, para tests unitarios."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from copy import deepcopy

from catalog.domain.evento import DatosEdicionEvento, Evento
from catalog.domain.repositories import FiltroEventos, ResultadoPublicacion
from catalog.domain.sector import Sector


class RepositorioEventosEnMemoria:
    """Implementa `RepositorioEventos` sobre una lista de eventos.

    Respeta el contrato del puerto: filtra publicados, ordena por `fecha_inicio` e `id`,
    cuenta solo publicados y devuelve la página pedida. La gestión registra los alcances
    recibidos para comprobar que el caso de uso los calcula desde el `Principal`. Si se
    construye con `error`, lo lanza en cualquier operación para probar la propagación de fallos.

    `resultados_publicacion` fuerza un desenlace por id (para simular una transición ganada por
    otro request); `antes_validar` y `antes_editar` permiten mutar la fila almacenada justo antes
    de la validación o de la UPDATE (para reproducir interleavings).
    """

    def __init__(self, eventos: Iterable[Evento] = (), *, error: Exception | None = None) -> None:
        self._eventos = [deepcopy(evento) for evento in eventos]
        self.error = error
        self.llamadas: list[tuple[int, int]] = []
        self.filtros: list[FiltroEventos | None] = []
        self.llamadas_owner: list[tuple[str, int, int]] = []
        self.lecturas: list[tuple[str, str | None]] = []
        self.lecturas_publicadas: list[str] = []
        self.escrituras: list[tuple[str, str | None]] = []
        self.datos_edicion: list[tuple[str, str | None, DatosEdicionEvento]] = []
        self.publicaciones_atomicas: list[tuple[str, str | None]] = []
        self.agregados: list[Evento] = []
        self.resultados_publicacion: dict[str, ResultadoPublicacion] = {}
        self.antes_validar: Callable[[Evento], None] | None = None
        self.antes_editar: Callable[[Evento], None] | None = None

    def _comprobar_error(self) -> None:
        if self.error is not None:
            raise self.error

    @staticmethod
    def _visible(evento: Evento, owner_id: str | None) -> bool:
        return owner_id is None or evento.owner_id == owner_id

    def _buscar(self, evento_id: str, owner_id: str | None) -> Evento | None:
        return next(
            (evento for evento in self._eventos if evento.id == evento_id and self._visible(evento, owner_id)),
            None,
        )

    def listar_publicados(
        self, page: int, size: int, filtro: FiltroEventos | None = None
    ) -> tuple[Sequence[Evento], int]:
        self.llamadas.append((page, size))
        self.filtros.append(filtro)
        self._comprobar_error()
        publicados = [evento for evento in self._eventos if evento.esta_publicado() and _cumple(evento, filtro)]
        ordenados = sorted(publicados, key=lambda evento: (evento.fecha_inicio, evento.id))
        inicio = (page - 1) * size
        return tuple(deepcopy(ordenados[inicio : inicio + size])), len(publicados)

    def localidades(self) -> dict[str, list[str]]:
        self._comprobar_error()
        mapa: dict[str, set[str]] = {}
        for evento in self._eventos:
            if evento.esta_publicado() and evento.provincia:
                mapa.setdefault(evento.provincia.strip(), set())
                if evento.ciudad:
                    mapa[evento.provincia.strip()].add(evento.ciudad.strip())
        return {p: sorted(cs) for p, cs in sorted(mapa.items())}

    def obtener_por_id(self, evento_id: str, owner_id: str | None) -> Evento | None:
        self.lecturas.append((evento_id, owner_id))
        self._comprobar_error()
        evento = self._buscar(evento_id, owner_id)
        return deepcopy(evento) if evento is not None else None

    def obtener_publicado_por_id(self, evento_id: str) -> Evento | None:
        self.lecturas_publicadas.append(evento_id)
        self._comprobar_error()
        evento = next((e for e in self._eventos if e.id == evento_id and e.esta_publicado()), None)
        return deepcopy(evento) if evento is not None else None

    def listar_por_owner(self, owner_id: str, page: int, size: int) -> tuple[Sequence[Evento], int]:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id es obligatorio para el listado propio")
        self.llamadas_owner.append((owner_id, page, size))
        self._comprobar_error()
        propios = [evento for evento in self._eventos if evento.owner_id == owner_id]
        ordenados = sorted(propios, key=lambda evento: (evento.publicado, evento.fecha_inicio, evento.id))
        inicio = (page - 1) * size
        return tuple(deepcopy(ordenados[inicio : inicio + size])), len(propios)

    def agregar(self, evento: Evento) -> None:
        self._comprobar_error()
        self._eventos.append(deepcopy(evento))
        self.agregados.append(deepcopy(evento))

    def editar(
        self,
        evento_id: str,
        owner_id: str | None,
        datos: DatosEdicionEvento,
        sectores: Sequence[Sector] | None = None,
    ) -> bool:
        self.escrituras.append((evento_id, owner_id))
        self.datos_edicion.append((evento_id, owner_id, deepcopy(datos)))
        self._comprobar_error()
        evento = self._buscar(evento_id, owner_id)
        if evento is None or evento.publicado:
            return False
        if self.antes_editar is not None:
            self.antes_editar(evento)
        if evento.publicado:
            return False
        evento.editar_basico(datos)
        if sectores is not None:
            evento.sectores = deepcopy(list(sectores))
        return True

    def publicar(self, evento_id: str, owner_id: str | None) -> bool:
        self.escrituras.append((evento_id, owner_id))
        self._comprobar_error()
        evento = self._buscar(evento_id, owner_id)
        if evento is None or evento.publicado:
            return False
        evento.publicado = True
        return True

    def publicar_atomico(
        self,
        evento_id: str,
        owner_id: str | None,
        *,
        validar: Callable[[Evento], None],
    ) -> ResultadoPublicacion:
        self.publicaciones_atomicas.append((evento_id, owner_id))
        self._comprobar_error()
        if evento_id in self.resultados_publicacion:
            return self.resultados_publicacion[evento_id]

        evento = self._buscar(evento_id, owner_id)
        if evento is None:
            return ResultadoPublicacion.NO_ENCONTRADO
        if evento.publicado:
            return ResultadoPublicacion.YA_PUBLICADO

        if self.antes_validar is not None:
            self.antes_validar(evento)
        validar(deepcopy(evento))
        evento.publicado = True
        return ResultadoPublicacion.PUBLICADO


class NotificadorSalesFalso:
    """Doble de `NotificadorSales`: registra los eventos notificados y puede simular una caída."""

    def __init__(self, responde: bool = True) -> None:
        self.responde = responde
        self.eventos: list[str] = []

    async def notificar_publicacion(self, evento_id: str) -> bool:
        self.eventos.append(evento_id)
        return self.responde


def _cumple(evento: Evento, filtro: FiltroEventos | None) -> bool:
    """Mismo criterio que la consulta SQL: texto, rango inclusivo, localidad y tipo."""
    if filtro is None:
        return True
    if filtro.texto:
        texto = filtro.texto.casefold()
        if texto not in evento.nombre.casefold() and texto not in evento.lugar.casefold():
            return False
    if filtro.desde is not None and evento.fecha_inicio < filtro.desde:
        return False
    if filtro.hasta is not None and evento.fecha_inicio > filtro.hasta:
        return False
    if filtro.provincia and (evento.provincia or "").strip().casefold() != filtro.provincia.strip().casefold():
        return False
    if filtro.ciudad and (evento.ciudad or "").strip().casefold() != filtro.ciudad.strip().casefold():
        return False
    return not (filtro.tipo and (evento.tipo.value if evento.tipo else None) != filtro.tipo)
