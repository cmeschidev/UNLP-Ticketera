"""Puertos del dominio: lo que recommendations necesita de afuera, sin saber cómo se implementa."""

from datetime import date, datetime
from typing import Protocol

from recommendations.domain.eventos import CompraHistorial, ResultadoCandidatos
from recommendations.domain.preferencias import Preferencia, Vista


class ProveedorDeCandidatos(Protocol):
    """Abstracción de obtención de candidatos (la caché vive detrás de esto).

    Una sola pasada paginada por pedido: sin consultas por candidato. Incluye eventos
    recientes pasados (`desde`) para que el motor resuelva las compras/vistas del perfil
    contra el mismo mapa, sin pedidos individuales. `maximo` cuenta eventos desde
    `desde_futuro` en adelante (no los pasados del perfil): así el tope no queda ocupado
    por eventos ya pasados ni sesga hacia lo ya ocurrido. `provincia`/`ciudad` acotan en
    catalog (la zona de la consulta); sin zona, la pasada es global.
    """

    async def obtener_eventos(
        self,
        desde: date,
        maximo: int,
        *,
        desde_futuro: date | None = None,
        provincia: str | None = None,
        ciudad: str | None = None,
    ) -> ResultadoCandidatos: ...


class CacheDeDatos(Protocol):
    """Caché compartida (Redis) con semántica del ADR-0003. Sincrónica: el caso de uso del
    motor la invoca en un hilo; las invalidaciones corren en los casos sincrónicos."""

    def obtener(self, clave: str, dato: str) -> str | None:
        """Valor o `None` (fallo de caché incluido: se cuenta como fallo, nunca rompe)."""
        ...

    def guardar(self, clave: str, valor: str, ttl_segundos: int) -> None: ...

    def borrar_con_patron(self, patron: str) -> None:
        """Borra las claves que matcheen el patrón (invalidación). Fallo = se ignora (manda el TTL)."""
        ...

    def estadisticas(self) -> dict:
        """`{"habilitada", "errores", "datos": {dato: {aciertos, fallos, tasa_aciertos}}}`."""
        ...


class ClienteVentas(Protocol):
    """Contratos internos de sales (rol `sales:recommendations_reader`)."""

    async def historial(self, usuario_id: str) -> list[CompraHistorial]: ...

    async def vendidos_por_evento(self) -> dict[str, int]: ...


class Reloj(Protocol):
    def ahora(self) -> datetime: ...


class PreferenciaRepository(Protocol):
    def por_usuario(self, usuario_id: str) -> Preferencia | None: ...

    def guardar(self, preferencia: Preferencia, ahora: datetime) -> Preferencia:
        """Upsert por `usuario_id` (crea o reemplaza); devuelve lo guardado con sus fechas."""
        ...


class VistaRepository(Protocol):
    def registrar(self, vista: Vista) -> bool:
        """Inserta la vista si no existe otra del mismo usuario y evento en el mismo minuto.

        Devuelve `True` si creó el registro y `False` si fue un duplicado del minuto.
        """
        ...

    def recientes(self, usuario_id: str, desde: datetime) -> list[Vista]:
        """Vistas del usuario desde `desde` (la ventana de actividad reciente), lo más nuevo primero."""
        ...

    def purgar_anteriores_a(self, corte: datetime) -> int:
        """Borra las vistas anteriores al corte (política de retención) y devuelve cuántas borró."""
        ...
