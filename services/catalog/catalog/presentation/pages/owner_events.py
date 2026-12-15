"""Páginas de gestión del organizador: mis eventos, alta, detalle, edición y publicación.

Las tres páginas resuelven la sesión con `resolve_page_session` (como `/`) y vuelven a autorizar en
cada handler que muta. Los casos de uso se invocan directamente del contenedor con `asyncio.to_thread`:
no hay llamadas HTTP internas a la API de `catalog`, ni a Sales ni a Payments. Los errores se muestran
como avisos genéricos o por campo; el detalle del fallo nunca llega a la interfaz.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.application.errors import SinPermiso
from catalog.domain.errors import DatoInvalido, EventoNoEncontrado, EventoYaPublicado, PublicacionInvalida
from catalog.domain.evento import (
    CIUDAD_MAX,
    DESCRIPCION_MAX,
    DIRECCION_MAX,
    LUGAR_MAX,
    MENSAJE_FIN_INCOMPLETO,
    MENSAJE_FIN_POSTERIOR,
    MENSAJE_VENTA_ANTERIOR,
    NOMBRE_MAX,
    PROVINCIA_MAX,
    ZONA_REFERENCIA,
    DatosEdicionEvento,
    Evento,
    inicio_utc_de,
    normalizar_texto_obligatorio,
    validar_tipo,
)
from catalog.domain.sector import (
    ASIENTOS_POR_FILA_DEFECTO,
    DatosSector,
    Sector,
    preview_asientos,
)
from catalog.presentation.pages.colores_tipo import COLORES_TIPO, etiqueta_de
from ticketera_auth import Principal, resolve_page_session
from ticketera_ui import logo_inicio, menu_usuario

TITULO_MIS_EVENTOS = "Mis eventos"
TITULO_NUEVO = "Nuevo evento"
TITULO_DETALLE = "Detalle del evento"
MENSAJE_SIN_PERMISO = "Sin permiso"
MENSAJE_NO_DISPONIBLE = "El catálogo no está disponible en este momento. Probá de nuevo en unos minutos."
MENSAJE_NO_ENCONTRADO = "Evento no encontrado"
MENSAJE_VACIO = "Todavía no creaste eventos. Guardá un borrador para empezar."
MENSAJE_CREADO = "Evento guardado correctamente"
MENSAJE_GUARDADO = "Cambios guardados correctamente"
MENSAJE_PUBLICADO = "Evento publicado"
MENSAJE_YA_PUBLICADO = "El evento ya está publicado."
AVISO_BORRADOR_RECUPERADO = "Recuperamos los datos de tu formulario. Revisalos y volvé a guardar."
TTL_BORRADOR_SEGUNDOS = 3600
ROLES_PROPIOS = ("event_owner",)
ROLES_DETALLE = ("admin", "event_owner")
TITULO_DESCARTE = "¿Estás seguro de que querés descartar los cambios?"
MENSAJE_DESCARTE = "Los cambios que no guardaste se van a perder."
TITULO_PUBLICACION = "¿Estás seguro de publicar el evento?"
TITULO_ERROR_PUBLICACION = "No se pudo publicar el evento"
AVISO_CATALOGO_PUBLICO = " se publicará en el catálogo público."
AVISO_INMUTABLE = "Una vez publicado, no vas a poder modificar los sectores, las capacidades ni los precios."
BOTON_SEGUIR_EDITANDO = "Seguir editando"
BOTON_DESCARTAR_CAMBIOS = "Descartar cambios"
BOTON_ACEPTAR = "Aceptar"

# Contenedor oscuro y controles claros sobre el tema de TiketeAR. El colorScheme claro garantiza un
# placeholder gris legible; los errores usan un rojo claro con contraste suficiente sobre el fondo.
CONTENEDOR_FONDO = "#161b24"
CONTENEDOR_BORDE = "#263042"
CONTENEDOR_TEXTO = "#e8edf4"
CONTENEDOR_AYUDA = "#9aa6b8"
FORMULARIO_FONDO = "#ffffff"
FORMULARIO_TEXTO = "#111827"
FORMULARIO_BORDE = "#cbd5e1"
FORMULARIO_ERROR = "#ff6b6b"
FORMULARIO_ERROR_TEXTO = "#ff9b9b"
AYUDA_VENTA = f"{MENSAJE_VENTA_ANTERIOR} Se interpreta en America/Argentina/Buenos_Aires."
LEGENDA_OBLIGATORIOS = "Los campos marcados con * son obligatorios."
VOLVER_MIS_EVENTOS = "Volver a Mis eventos"

# Los campos son claros sobre el tema oscuro. Sin esto, el autocompletado nativo pinta el fondo con
# el esquema del navegador y deja el texto ilegible en claro y en oscuro. El box-shadow interior
# cubre también el estado de foco, la selección y la pérdida de foco.
CSS_AUTOFILL = """
input:-webkit-autofill,
input:-webkit-autofill:hover,
input:-webkit-autofill:focus,
input:-webkit-autofill:active,
textarea:-webkit-autofill,
textarea:-webkit-autofill:hover,
textarea:-webkit-autofill:focus,
textarea:-webkit-autofill:active,
select:-webkit-autofill,
select:-webkit-autofill:hover,
select:-webkit-autofill:focus,
select:-webkit-autofill:active {
  -webkit-text-fill-color: #111827 !important;
  -webkit-box-shadow: 0 0 0 1000px #ffffff inset !important;
  box-shadow: 0 0 0 1000px #ffffff inset !important;
  caret-color: #111827;
  color: #111827 !important;
}

input:autofill,
input:autofill:hover,
input:autofill:focus,
input:autofill:active,
textarea:autofill,
textarea:autofill:hover,
textarea:autofill:focus,
textarea:autofill:active,
select:autofill,
select:autofill:hover,
select:autofill:focus,
select:autofill:active {
  background-color: #ffffff !important;
  color: #111827 !important;
  caret-color: #111827;
}

input::selection,
textarea::selection,
select::selection {
  background: #4fa8dc;
  color: #0d1117;
}
"""


def _evento_id_de_url(url: object) -> str | None:
    """Extrae el id de `/owner/events/<id>`; `/owner/events/nuevo` no coincide."""
    partes = [parte for parte in urlsplit(str(url)).path.split("/") if parte]
    if len(partes) == 3 and partes[:2] == ["owner", "events"] and partes[2] != "nuevo":
        return partes[2]
    return None


def _operacion_de_url(url: object) -> str:
    """Identifica la operación concreta del formulario: alta o detalle de un evento."""
    evento_id = _evento_id_de_url(url)
    return f"detalle:{evento_id}" if evento_id is not None else "nuevo"


def _ahora_epoch() -> float:
    """Reloj del TTL del borrador; los tests pueden reemplazarlo por uno fijo."""
    return datetime.now(UTC).timestamp()


def _vista_evento(evento: Evento) -> dict[str, str]:
    """Convierte la entidad a datos primitivos, seguros para el estado de Reflex."""
    return {
        "id": evento.id,
        "nombre": evento.nombre,
        "descripcion": evento.descripcion or "",
        "fecha_inicio": str(evento.fecha_inicio),
        "hora_inicio": str(evento.hora_inicio),
        "fecha_fin": "" if evento.fecha_fin is None else str(evento.fecha_fin),
        "hora_fin": "" if evento.hora_fin is None else str(evento.hora_fin),
        "lugar": evento.lugar,
        "direccion": evento.direccion or "",
        "inicio_venta": evento.inicio_venta.isoformat(),
        "owner_id": evento.owner_id,
        "estado": "Publicado" if evento.publicado else "Borrador",
        "tipo": etiqueta_de(evento.tipo),
    }


CAMPOS_FORMULARIO = (
    "nombre",
    "descripcion",
    "lugar",
    "direccion",
    "ciudad",
    "provincia",
    "fecha_inicio",
    "hora_inicio",
    "fecha_fin",
    "hora_fin",
    "inicio_venta",
    "tipo",
)
MENSAJE_TIPO_FALTANTE = "Elegí el tipo del evento"
OPCIONES_TIPO = tuple((tipo.value, color.etiqueta) for tipo, color in COLORES_TIPO.items())


def _campos_del_formulario(form_data: dict) -> dict[str, str]:
    """Copia los campos del submit, incluidos los valores de autofill.

    El navegador autocompleta sin disparar `on_change`, así que el estado puede no reflejar
    lo enviado: el borrador se toma siempre de `form_data`.
    """
    return {campo: "" if form_data.get(campo) is None else str(form_data.get(campo)) for campo in CAMPOS_FORMULARIO}


def _sectores_comparables(sectores: list[dict]) -> tuple[tuple[str, str, bool, str, str], ...]:
    """Proyección semántica de los sectores: ignora preview, errores y el orden de las claves."""
    return tuple(
        (
            str(sector.get("id") or ""),
            str(sector.get("nombre") or ""),
            bool(sector.get("es_numerado", True)),
            str(sector.get("capacidad") or "").strip(),
            str(sector.get("precio") or "").strip(),
        )
        for sector in sectores
    )


def _instantanea(campos: dict[str, str], sectores: list[dict]) -> dict:
    """Estado mínimo necesario para saber si el formulario tiene cambios sin guardar."""
    return {
        "campos": {campo: str(campos.get(campo) or "") for campo in CAMPOS_FORMULARIO},
        "sectores": deepcopy(sectores),
    }


def _comparable(instantanea: dict) -> tuple[tuple[str, ...], tuple[tuple[str, str, bool, str, str], ...]]:
    campos = instantanea.get("campos") or {}
    return (
        tuple(str(campos.get(campo) or "") for campo in CAMPOS_FORMULARIO),
        _sectores_comparables(list(instantanea.get("sectores") or [])),
    )


def _validar_formulario(form_data: dict) -> tuple[DatosEdicionEvento | None, dict[str, str]]:
    """Valida los campos y devuelve *todos* los errores, no solo el primero.

    `inicio_venta` llega como `datetime-local` (sin zona); se interpreta en la zona de referencia
    del proyecto para que el dominio reciba siempre un valor consciente de la zona horaria. El fin
    es obligatorio en la interfaz y debe ser estrictamente posterior al inicio; el dominio y la API
    lo siguen aceptando opcional para no romper los eventos anteriores ni la carga del dataset.
    """
    errores: dict[str, str] = {}
    textos: dict[str, str] = {}

    for campo, maximo, saltos in (
        ("nombre", NOMBRE_MAX, False),
        ("descripcion", DESCRIPCION_MAX, True),
        ("lugar", LUGAR_MAX, False),
        ("direccion", DIRECCION_MAX, False),
    ):
        try:
            textos[campo] = normalizar_texto_obligatorio(form_data.get(campo), campo, maximo, permitir_saltos=saltos)
        except DatoInvalido as exc:
            errores[campo] = exc.mensaje

    for campo, maximo in (("ciudad", CIUDAD_MAX), ("provincia", PROVINCIA_MAX)):
        crudo = str(form_data.get(campo) or "").strip()
        if not crudo:
            textos[campo] = ""
            continue
        try:
            textos[campo] = normalizar_texto_obligatorio(crudo, campo, maximo)
        except DatoInvalido as exc:
            errores[campo] = exc.mensaje
            textos[campo] = ""

    try:
        fecha_inicio = date.fromisoformat(str(form_data.get("fecha_inicio", "")))
    except ValueError:
        errores["fecha_inicio"] = "Ingresá una fecha válida"
        fecha_inicio = None
    try:
        hora_inicio = time.fromisoformat(str(form_data.get("hora_inicio", "")))
    except ValueError:
        errores["hora_inicio"] = "Ingresá una hora válida"
        hora_inicio = None

    fecha_fin: date | None = None
    hora_fin: time | None = None
    valor_fecha_fin = str(form_data.get("fecha_fin", "")).strip()
    valor_hora_fin = str(form_data.get("hora_fin", "")).strip()
    if not valor_fecha_fin and not valor_hora_fin:
        errores["fecha_fin"] = MENSAJE_FIN_INCOMPLETO
        errores["hora_fin"] = MENSAJE_FIN_INCOMPLETO
    else:
        if not valor_fecha_fin:
            errores["fecha_fin"] = "Completá la fecha de fin"
        else:
            try:
                fecha_fin = date.fromisoformat(valor_fecha_fin)
            except ValueError:
                errores["fecha_fin"] = "Ingresá una fecha válida"
        if not valor_hora_fin:
            errores["hora_fin"] = "Completá la hora de fin"
        else:
            try:
                hora_fin = time.fromisoformat(valor_hora_fin)
            except ValueError:
                errores["hora_fin"] = "Ingresá una hora válida"
    if (
        fecha_fin is not None
        and hora_fin is not None
        and "fecha_inicio" not in errores
        and "hora_inicio" not in errores
        and inicio_utc_de(fecha_fin, hora_fin) <= inicio_utc_de(fecha_inicio, hora_inicio)
    ):
        errores["hora_fin"] = MENSAJE_FIN_POSTERIOR

    inicio_venta: datetime | None = None
    valor_inicio_venta = str(form_data.get("inicio_venta", "")).replace("Z", "+00:00")
    try:
        inicio_venta = datetime.fromisoformat(valor_inicio_venta)
    except ValueError:
        errores["inicio_venta"] = "Ingresá una fecha y hora válidas"
    else:
        if inicio_venta.tzinfo is None or inicio_venta.utcoffset() is None:
            inicio_venta = inicio_venta.replace(tzinfo=ZONA_REFERENCIA)
        if (
            "fecha_inicio" not in errores
            and "hora_inicio" not in errores
            and inicio_venta >= inicio_utc_de(fecha_inicio, hora_inicio)
        ):
            errores["inicio_venta"] = MENSAJE_VENTA_ANTERIOR

    tipo = str(form_data.get("tipo") or "").strip()
    if not tipo:
        errores["tipo"] = MENSAJE_TIPO_FALTANTE
    else:
        try:
            validar_tipo(tipo)
        except DatoInvalido as exc:
            errores["tipo"] = exc.mensaje

    if errores:
        return None, errores

    return (
        DatosEdicionEvento(
            nombre=textos["nombre"],
            descripcion=textos["descripcion"],
            lugar=textos["lugar"],
            direccion=textos["direccion"],
            fecha_inicio=fecha_inicio,
            hora_inicio=hora_inicio,
            inicio_venta=inicio_venta,
            tipo=tipo,
            fecha_fin=fecha_fin,
            hora_fin=hora_fin,
            ciudad=textos["ciudad"] or None,
            provincia=textos["provincia"] or None,
        ),
        {},
    )


def _form_a_datos(form_data: dict) -> DatosEdicionEvento:
    """Envoltorio compatible: lanza el primer error para llamadas internas y tests."""
    datos, errores = _validar_formulario(form_data)
    if errores:
        campo = next(iter(errores))
        raise DatoInvalido(campo, errores[campo])
    return datos


SECCION_SECTORES = "Sectores"
AYUDA_SECTORES = (
    "Definí las zonas y sus precios. Los sectores numerados generan butacas automáticamente; "
    "los generales son de acceso libre y no tienen butacas."
)
SUGERENCIA_VIP = "VIP"


def _preview_de(capacidad: int, es_numerado: bool, asientos_por_fila: int = ASIENTOS_POR_FILA_DEFECTO) -> dict:
    """Previsualización acotada para el estado del formulario; vacía para sectores generales o layouts inválidos."""
    vacia = {"filas": [], "cantidad_filas": 0, "cantidad_asientos": 0, "filas_adicionales": 0}
    if not es_numerado or capacidad <= 0:
        return vacia
    try:
        vista = preview_asientos("nuevo", capacidad, asientos_por_fila)
    except ValueError:
        return vacia
    return {
        "filas": [
            {"fila": fila.fila, "asientos": [asiento.numero for asiento in fila.asientos]} for fila in vista.filas
        ],
        "cantidad_filas": vista.cantidad_filas,
        "cantidad_asientos": vista.cantidad_asientos,
        "filas_adicionales": vista.filas_adicionales,
    }


def _entero(valor: object, defecto: int = 0) -> int:
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return defecto


def _sector_estado(
    *,
    sector_id: str = "",
    nombre: str = "",
    es_numerado: bool = True,
    capacidad: str = "",
    precio: str = "",
    asientos_por_fila: str = str(ASIENTOS_POR_FILA_DEFECTO),
    sugerido: bool = False,
) -> dict:
    """Sector editable del formulario, con la previsualización ya calculada."""
    capacidad_numero = _entero(capacidad)
    datos = {
        "id": sector_id,
        "nombre": nombre,
        "es_numerado": es_numerado,
        "capacidad": capacidad,
        "precio": precio,
        "asientos_por_fila": asientos_por_fila if es_numerado else None,
        "sugerido": sugerido,
        "error": "",
    }
    datos.update(_preview_de(capacidad_numero, es_numerado, _entero(asientos_por_fila)))
    return datos


def _sector_vip_sugerido() -> dict:
    """Sector VIP inicial del alta: editable, eliminable y no persistido si queda vacío."""
    return _sector_estado(nombre=SUGERENCIA_VIP, es_numerado=True, sugerido=True)


def _vista_sector_de_evento(sector: Sector) -> dict:
    """Convierte un `Sector` del agregado al diccionario editable del formulario."""
    vista = sector.preview()
    return {
        "id": sector.id,
        "nombre": sector.nombre,
        "es_numerado": sector.es_numerado,
        "capacidad": str(sector.capacidad),
        "precio": f"{sector.precio:.2f}",
        "asientos_por_fila": None if sector.asientos_por_fila is None else str(sector.asientos_por_fila),
        "sugerido": False,
        "error": "",
        "filas": []
        if vista is None
        else [{"fila": fila.fila, "asientos": [asiento.numero for asiento in fila.asientos]} for fila in vista.filas],
        "cantidad_filas": sector.cantidad_filas,
        "cantidad_asientos": sector.cantidad_asientos,
        "filas_adicionales": 0 if vista is None else vista.filas_adicionales,
    }


def _sector_vacio_sugerido(sector: dict) -> bool:
    """Un VIP sugerido que nadie completó no se envía: no se persiste un sector incompleto."""
    return (
        bool(sector.get("sugerido"))
        and not str(sector.get("capacidad") or "").strip()
        and not str(sector.get("precio") or "").strip()
    )


def _sectores_para_guardar(sectores: list[dict]) -> tuple[list[DatosSector], bool, list[dict]]:
    """Valida la configuración de sectores y devuelve los datos, el resultado y la vista con errores."""
    datos: list[DatosSector] = []
    valido = True
    vista: list[dict] = []
    for original in sectores:
        item = dict(original)
        item["error"] = ""
        if _sector_vacio_sugerido(item):
            vista.append(item)
            continue
        try:
            capacidad = int(str(item.get("capacidad") or "").strip())
        except (TypeError, ValueError):
            item["error"] = "Ingresá una capacidad entera mayor que cero"
            valido = False
            vista.append(item)
            continue
        try:
            precio = Decimal(str(item.get("precio") or "").strip().replace(",", "."))
        except (InvalidOperation, TypeError, ValueError):
            item["error"] = "Ingresá un precio válido"
            valido = False
            vista.append(item)
            continue
        try:
            es_numerado = bool(item.get("es_numerado", True))
            sector = Sector(
                id=str(item.get("id") or "nuevo"),
                nombre=str(item.get("nombre") or ""),
                es_numerado=es_numerado,
                capacidad=capacidad,
                precio=precio,
                asientos_por_fila=(_entero(item.get("asientos_por_fila"), defecto=0) if es_numerado else None),
            )
        except DatoInvalido as exc:
            item["error"] = exc.mensaje
            valido = False
            vista.append(item)
            continue
        datos.append(
            DatosSector(
                nombre=sector.nombre,
                es_numerado=sector.es_numerado,
                capacidad=sector.capacidad,
                precio=sector.precio,
                asientos_por_fila=sector.asientos_por_fila,
                id=str(item["id"]) if item.get("id") else None,
            )
        )
        item["nombre"] = sector.nombre
        item["capacidad"] = str(sector.capacidad)
        item["precio"] = f"{sector.precio:.2f}"
        item["asientos_por_fila"] = None if sector.asientos_por_fila is None else str(sector.asientos_por_fila)
        item.update(
            _preview_de(sector.capacidad, sector.es_numerado, sector.asientos_por_fila or ASIENTOS_POR_FILA_DEFECTO)
        )
        vista.append(item)
    return datos, valido, vista


def _sincronizar_campos(state, form_data: dict) -> None:
    """Conserva lo ingresado en el estado para conservar los valores tras un error."""
    for campo in CAMPOS_FORMULARIO:
        valor = form_data.get(campo)
        setattr(state, campo, str(valor) if valor is not None else "")
    FormularioEventoState._recalcular_cambios(state)


async def _principal_o_respuesta(state, roles: tuple[str, ...]):
    """Resuelve la sesión; devuelve `(principal, redirect)` y refleja el fallo en el estado."""
    c = container_module.get_container()
    session = await resolve_page_session(
        state.router.headers.cookie,
        str(state.router.url),
        roles,
        config=c.auth_config,
        validator=c.validator,
    )
    principal = getattr(session, "principal", None)
    state.roles = sorted(principal.roles) if principal is not None else []
    if session.redirect_to:
        return None, rx.redirect(session.redirect_to)
    if session.unavailable:
        state.estado = "no_disponible"
        return None, None
    if session.forbidden:
        state.estado = "sin_permiso"
        return None, None
    return principal, None


class MisEventosState(rx.State):
    """Listado paginado de los eventos propios; nunca un listado global."""

    estado: str = "cargando"  # cargando | ok | vacio | sin_permiso | no_disponible
    eventos: list[dict] = []
    total: int = 0
    page: int = 1
    roles: list[str] = []
    mensaje: str = ""  # confirmación visible en el render actual
    notificacion: str = ""  # marcador one-shot escrito por los handlers de gestión

    @rx.var
    def es_owner(self) -> bool:
        return "event_owner" in self.roles

    @rx.var
    def es_admin(self) -> bool:
        return "admin" in self.roles

    @rx.var
    def es_customer(self) -> bool:
        return "customer" in self.roles

    @rx.var
    def puede_crear_evento(self) -> bool:
        return "event_owner" in self.roles and self.estado in ("ok", "vacio")

    @rx.var
    def ultima_pagina(self) -> bool:
        return self.page * uc.TAMANIO_POR_DEFECTO >= self.total

    @rx.event
    async def on_load(self):
        self.estado = "cargando"
        self.roles = []
        mensaje = self.notificacion
        self.notificacion = ""
        self.mensaje = ""
        principal, respuesta = await _principal_o_respuesta(self, ROLES_PROPIOS)
        if respuesta is not None or principal is None:
            return respuesta
        self.mensaje = mensaje
        return await MisEventosState._cargar(self, principal)

    async def _cargar(self, principal: Principal):
        c = container_module.get_container()
        self.estado = "cargando"
        try:
            pagina = await asyncio.to_thread(
                uc.ListarEventosPropios(c.repositorio_eventos),
                principal,
                page=self.page,
                size=uc.TAMANIO_POR_DEFECTO,
            )
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        except Exception:  # noqa: BLE001 - la interfaz nunca expone el detalle del fallo
            self.estado = "no_disponible"
            return None
        self.eventos = [_vista_evento(evento) for evento in pagina.eventos]
        self.total = pagina.total
        self.estado = "vacio" if not self.eventos else "ok"
        return None

    @rx.event
    async def pagina_anterior(self):
        if self.estado == "cargando" or self.page <= 1:
            return None
        principal, respuesta = await _principal_o_respuesta(self, ROLES_PROPIOS)
        if respuesta is not None or principal is None:
            return respuesta
        self.page -= 1
        return await MisEventosState._cargar(self, principal)

    @rx.event
    async def pagina_siguiente(self):
        if self.estado == "cargando" or self.ultima_pagina:
            return None
        principal, respuesta = await _principal_o_respuesta(self, ROLES_PROPIOS)
        if respuesta is not None or principal is None:
            return respuesta
        self.page += 1
        return await MisEventosState._cargar(self, principal)


class FormularioEventoState(rx.State):
    """Alta, detalle, edición y publicación sobre los casos de uso existentes."""

    modo: str = "detalle"  # nuevo | detalle
    estado: str = "cargando"  # cargando | ok | sin_permiso | no_disponible | no_encontrado
    evento_id: str = ""
    nombre: str = ""
    descripcion: str = ""
    lugar: str = ""
    direccion: str = ""
    ciudad: str = ""
    provincia: str = ""
    fecha_inicio: str = ""
    hora_inicio: str = ""
    fecha_fin: str = ""
    hora_fin: str = ""
    inicio_venta: str = ""
    tipo: str = ""
    sectores: list[dict] = []
    owner_id: str = ""
    publicado: bool = False
    errores: dict[str, str] = {}
    mensaje: str = ""
    guardando: bool = False
    publicando: bool = False
    confirmando: bool = False
    confirmando_descarte: bool = False
    hay_cambios: bool = False
    alerta_publicacion: str = ""  # motivo visible cuando el dominio rechaza la publicación
    roles: list[str] = []
    aviso_borrador: str = ""  # aviso ámbar visible al recuperar un borrador
    # Borrador backend-only: nunca se hidrata al cliente. Se liga al usuario autorizado y a
    # la operación concreta (alta o detalle:<id>) para no reetiquetar datos de otra sesión.
    _borrador: dict = {}
    # Instantánea de los datos persistidos (o del formulario vacío) para detectar cambios sin guardar.
    _original: dict = {}
    _usuario_autorizado: str = ""
    _operacion_autorizada: str = ""

    @rx.var
    def es_owner(self) -> bool:
        return "event_owner" in self.roles

    @rx.var
    def es_admin(self) -> bool:
        return "admin" in self.roles

    @rx.var
    def es_customer(self) -> bool:
        return "customer" in self.roles

    @rx.var
    def etiqueta_estado(self) -> str:
        return "Publicado" if self.publicado else "Borrador"

    @rx.var
    def etiqueta_tipo(self) -> str:
        try:
            return etiqueta_de(self.tipo) or "Sin tipo"
        except ValueError:
            return "Sin tipo"

    @rx.var
    def tiene_sectores(self) -> bool:
        return bool(self.sectores)

    @rx.var
    def puede_editar_sectores(self) -> bool:
        """El dueño edita sectores solo en borrador; un admin los ve en solo lectura."""
        return not self.publicado and not self.es_admin

    def _instantanea_actual(self) -> dict:
        return _instantanea({campo: getattr(self, campo) for campo in CAMPOS_FORMULARIO}, list(self.sectores))

    def _fijar_base(self) -> None:
        """Fija el estado de referencia: formulario vacío o evento recién cargado/guardado."""
        self._original = FormularioEventoState._instantanea_actual(self)
        self.hay_cambios = False

    def _recalcular_cambios(self) -> None:
        self.hay_cambios = _comparable(FormularioEventoState._instantanea_actual(self)) != _comparable(
            self._original or {}
        )

    def _restaurar_base(self) -> None:
        """Vuelve a los datos persistidos sin tocar el evento guardado."""
        base = self._original or {}
        campos = base.get("campos") or {}
        for campo in CAMPOS_FORMULARIO:
            setattr(self, campo, str(campos.get(campo) or ""))
        sectores = base.get("sectores")
        if sectores is None:
            self.sectores = [_sector_vip_sugerido()] if self.modo == "nuevo" else []
        else:
            self.sectores = deepcopy(sectores)
        self.errores = {}
        self.mensaje = ""
        FormularioEventoState._recalcular_cambios(self)

    def _limpiar_formulario(self) -> None:
        self.evento_id = ""
        self.nombre = ""
        self.descripcion = ""
        self.lugar = ""
        self.direccion = ""
        self.ciudad = ""
        self.provincia = ""
        self.fecha_inicio = ""
        self.hora_inicio = ""
        self.fecha_fin = ""
        self.hora_fin = ""
        self.inicio_venta = ""
        self.tipo = ""
        self.sectores = [_sector_vip_sugerido()]
        self.owner_id = ""
        self.publicado = False
        self.errores = {}
        self.mensaje = ""
        self.aviso_borrador = ""
        self.guardando = False
        self.publicando = False
        self.confirmando = False
        self.confirmando_descarte = False
        self.alerta_publicacion = ""
        FormularioEventoState._fijar_base(self)

    def _borrador_vigente(self, borrador: dict) -> bool:
        try:
            guardado_en = float(borrador.get("guardado_en", 0))
        except (TypeError, ValueError):
            return False
        return _ahora_epoch() - guardado_en < TTL_BORRADOR_SEGUNDOS

    def _descartar_si_incompatible(self, usuario_id: str, operacion: str) -> None:
        """Elimina un borrador de otro usuario, otra operación o ya vencido.

        Se ejecuta antes de reasignar la identidad y la operación de la página: un borrador
        incompatible nunca se reetiqueta ni se restaura para la sesión actual.
        """
        borrador = self._borrador
        if not borrador:
            return
        if (
            borrador.get("usuario_id") != usuario_id
            or borrador.get("operacion") != operacion
            or not FormularioEventoState._borrador_vigente(self, borrador)
        ):
            self._borrador = {}
            self.aviso_borrador = ""

    def _preparar_operacion(self, usuario_id: str, operacion: str) -> None:
        FormularioEventoState._descartar_si_incompatible(self, usuario_id, operacion)
        self._usuario_autorizado = usuario_id
        self._operacion_autorizada = operacion

    def _capturar_borrador(self, form_data: dict) -> None:
        """Guarda los campos enviados antes de resolver la sesión.

        Si el submit dispara la renovación del token, el redirect ya no puede recuperar
        `form_data`; este borrador sobrevive en el estado backend-only hasta que la página
        vuelve a cargarse con la misma identidad y la misma operación.
        """
        usuario_id = self._usuario_autorizado
        operacion = _operacion_de_url(self.router.url)
        if not usuario_id or operacion != self._operacion_autorizada:
            return
        if self._borrador and (
            self._borrador.get("usuario_id") != usuario_id or self._borrador.get("operacion") != operacion
        ):
            self._borrador = {}
        self._borrador = {
            "usuario_id": usuario_id,
            "operacion": operacion,
            "guardado_en": _ahora_epoch(),
            "campos": _campos_del_formulario(form_data),
            "sectores": deepcopy(getattr(self, "sectores", [])),
        }

    def _restaurar_borrador(self, usuario_id: str, operacion: str) -> bool:
        """Restaura los campos solo tras autorizar, confirmar la identidad y la operación."""
        borrador = self._borrador
        if not borrador:
            return False
        if (
            borrador.get("usuario_id") != usuario_id
            or borrador.get("operacion") != operacion
            or not FormularioEventoState._borrador_vigente(self, borrador)
        ):
            self._borrador = {}
            return False
        campos = borrador.get("campos") or {}
        for campo in CAMPOS_FORMULARIO:
            valor = campos.get(campo)
            setattr(self, campo, str(valor) if valor is not None else "")
        self.sectores = deepcopy(borrador.get("sectores") or [])
        self._borrador = {}
        self.errores = {}
        self.mensaje = ""
        self.aviso_borrador = AVISO_BORRADOR_RECUPERADO
        FormularioEventoState._recalcular_cambios(self)
        return True

    def _descartar_borrador(self, *, limpiar_campos: bool = False) -> None:
        self._borrador = {}
        self.aviso_borrador = ""
        if limpiar_campos and not self.publicado:
            FormularioEventoState._restaurar_base(self)

    def _desde_evento(self, evento: Evento) -> None:
        self.evento_id = evento.id
        self.nombre = evento.nombre
        self.descripcion = evento.descripcion or ""
        self.lugar = evento.lugar
        self.direccion = evento.direccion or ""
        self.ciudad = evento.ciudad or ""
        self.provincia = evento.provincia or ""
        self.fecha_inicio = str(evento.fecha_inicio)
        self.hora_inicio = evento.hora_inicio.strftime("%H:%M")
        self.fecha_fin = "" if evento.fecha_fin is None else str(evento.fecha_fin)
        self.hora_fin = "" if evento.hora_fin is None else evento.hora_fin.strftime("%H:%M")
        self.inicio_venta = evento.inicio_venta.astimezone(ZONA_REFERENCIA).strftime("%Y-%m-%dT%H:%M")
        self.tipo = "" if evento.tipo is None else evento.tipo.value
        self.sectores = [_vista_sector_de_evento(sector) for sector in evento.sectores]
        self.owner_id = evento.owner_id
        self.publicado = evento.publicado
        FormularioEventoState._fijar_base(self)

    async def _notificar(self, mensaje: str) -> None:
        """Deja un marcador one-shot en Mis eventos; la URL nunca transporta el mensaje."""
        destino = await self.get_state(MisEventosState)
        destino.notificacion = mensaje
        destino.mensaje = ""

    @rx.event
    def revalidar_campo(self, campo: str, valor: str):
        """Refresca el error del campo editado y recalcula el de inicio de venta."""
        if campo not in CAMPOS_FORMULARIO:
            return None
        setattr(self, campo, valor)
        valores = {nombre: getattr(self, nombre) for nombre in CAMPOS_FORMULARIO}
        valores[campo] = valor
        _, errores = _validar_formulario(valores)

        anterior = dict(self.errores)
        for nombre in anterior:
            if nombre in errores:
                self.errores[nombre] = errores[nombre]
            else:
                self.errores.pop(nombre, None)
        dependientes = ("inicio_venta", "fecha_fin", "hora_fin")
        if campo in {"fecha_inicio", "hora_inicio", *dependientes} or set(dependientes) & set(anterior):
            for nombre in dependientes:
                if nombre in errores:
                    self.errores[nombre] = errores[nombre]
                else:
                    self.errores.pop(nombre, None)
        FormularioEventoState._recalcular_cambios(self)
        return None

    @rx.event
    async def on_load_nuevo(self):
        principal, respuesta = await _principal_o_respuesta(self, ROLES_PROPIOS)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        self.modo = "nuevo"
        self.estado = "ok"
        operacion = _operacion_de_url(self.router.url)
        FormularioEventoState._preparar_operacion(self, principal.user_id, operacion)
        FormularioEventoState._limpiar_formulario(self)
        FormularioEventoState._restaurar_borrador(self, principal.user_id, operacion)
        return None

    @rx.event
    async def on_load_detalle(self):
        principal, respuesta = await _principal_o_respuesta(self, ROLES_DETALLE)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        evento_id = _evento_id_de_url(self.router.url)
        if evento_id is None:
            self.estado = "no_encontrado"
            return None
        c = container_module.get_container()
        try:
            evento = await asyncio.to_thread(uc.ObtenerEvento(c.repositorio_eventos), principal, evento_id)
        except EventoNoEncontrado:
            self.estado = "no_encontrado"
            return None
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        except Exception:  # noqa: BLE001
            self.estado = "no_disponible"
            return None
        self.modo = "detalle"
        self.estado = "ok"
        operacion = _operacion_de_url(self.router.url)
        FormularioEventoState._preparar_operacion(self, principal.user_id, operacion)
        FormularioEventoState._desde_evento(self, evento)
        # Las confirmaciones viven en el estado de Mis eventos; la URL no las transporta ni las genera.
        self.mensaje = ""
        self.aviso_borrador = ""
        if evento.publicado:
            # Una edición pendiente no se restaura sobre un evento que ya se publicó.
            FormularioEventoState._descartar_borrador(self)
        else:
            FormularioEventoState._restaurar_borrador(self, principal.user_id, operacion)
        return None

    @rx.event
    def agregar_sector(self):
        self.sectores = [*self.sectores, _sector_estado(nombre="", es_numerado=True)]
        FormularioEventoState._recalcular_cambios(self)
        return None

    @rx.event
    def eliminar_sector(self, indice: int):
        if 0 <= indice < len(self.sectores):
            self.sectores = [sector for posicion, sector in enumerate(self.sectores) if posicion != indice]
            FormularioEventoState._recalcular_cambios(self)
        return None

    @rx.event
    def actualizar_sector(self, indice: int, campo: str, valor: str):
        """Actualiza un sector conservando el orden de creación y recalculando la preview."""
        if not (0 <= indice < len(self.sectores)):
            return None
        if campo not in {"nombre", "capacidad", "precio", "es_numerado", "asientos_por_fila"}:
            return None
        item = dict(self.sectores[indice])
        if campo == "es_numerado":
            item["es_numerado"] = str(valor) == "numerado"
            if item["es_numerado"]:
                item["asientos_por_fila"] = str(item.get("asientos_por_fila") or ASIENTOS_POR_FILA_DEFECTO)
            else:
                item["asientos_por_fila"] = None
        else:
            item[campo] = str(valor)
        item["sugerido"] = False
        item["error"] = ""
        capacidad_numero = _entero(item.get("capacidad"))
        item.update(
            _preview_de(
                capacidad_numero,
                item["es_numerado"],
                _entero(item.get("asientos_por_fila")),
            )
        )
        self.sectores = [item if posicion == indice else sector for posicion, sector in enumerate(self.sectores)]
        FormularioEventoState._recalcular_cambios(self)
        return None

    @rx.event
    async def crear(self, form_data: dict):
        if self.guardando:
            return None
        FormularioEventoState._capturar_borrador(self, form_data)
        principal, respuesta = await _principal_o_respuesta(self, ROLES_PROPIOS)
        if respuesta is not None:
            return respuesta
        if principal is None:
            # Sin identidad verificable no se conserva un borrador capturado con la sesión anterior.
            FormularioEventoState._descartar_borrador(self)
            return None
        FormularioEventoState._preparar_operacion(self, principal.user_id, _operacion_de_url(self.router.url))
        _sincronizar_campos(self, form_data)
        datos, errores = _validar_formulario(form_data)
        if errores:
            self.errores = errores
            self.mensaje = ""
            return None
        sectores, sectores_validos, vista = _sectores_para_guardar(list(getattr(self, "sectores", [])))
        self.sectores = vista
        if not sectores_validos:
            self.errores = {"sectores": "Revisá la configuración de sectores"}
            self.mensaje = ""
            return None
        self.guardando = True
        self.errores = {}
        self.mensaje = ""
        c = container_module.get_container()
        try:
            await asyncio.to_thread(uc.CrearEvento(c.repositorio_eventos), principal, datos, sectores)
        except DatoInvalido as exc:
            self.errores[exc.campo] = exc.mensaje
            return None
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        except Exception:  # noqa: BLE001 - aviso genérico, sin detalle interno
            self.mensaje = MENSAJE_NO_DISPONIBLE
            return None
        finally:
            self.guardando = False
        FormularioEventoState._descartar_borrador(self)
        await self._notificar(MENSAJE_CREADO)
        return rx.redirect("/owner/events", replace=True)

    @rx.event
    async def guardar(self, form_data: dict):
        if self.guardando or self.publicado:
            return None
        FormularioEventoState._capturar_borrador(self, form_data)
        principal, respuesta = await _principal_o_respuesta(self, ROLES_DETALLE)
        if respuesta is not None:
            return respuesta
        if principal is None:
            # Sin identidad verificable no se conserva un borrador capturado con la sesión anterior.
            FormularioEventoState._descartar_borrador(self)
            return None
        FormularioEventoState._preparar_operacion(self, principal.user_id, _operacion_de_url(self.router.url))
        _sincronizar_campos(self, form_data)
        datos, errores = _validar_formulario(form_data)
        if errores:
            self.errores = errores
            self.mensaje = ""
            return None
        sectores: list[DatosSector] | None = None
        if "admin" not in self.roles:
            sectores, sectores_validos, vista = _sectores_para_guardar(list(getattr(self, "sectores", [])))
            self.sectores = vista
            if not sectores_validos:
                self.errores = {"sectores": "Revisá la configuración de sectores"}
                self.mensaje = ""
                return None
        self.guardando = True
        self.errores = {}
        self.mensaje = ""
        c = container_module.get_container()
        try:
            guardado = await asyncio.to_thread(
                uc.EditarEvento(c.repositorio_eventos), principal, self.evento_id, datos, sectores
            )
        except DatoInvalido as exc:
            self.errores[exc.campo] = exc.mensaje
            self.mensaje = ""
            return None
        except EventoNoEncontrado:
            self.estado = "no_encontrado"
            return None
        except EventoYaPublicado:
            self.publicado = True
            self.mensaje = MENSAJE_YA_PUBLICADO
            return None
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        except Exception:  # noqa: BLE001
            self.mensaje = MENSAJE_NO_DISPONIBLE
            return None
        finally:
            self.guardando = False
        FormularioEventoState._desde_evento(self, guardado)
        FormularioEventoState._descartar_borrador(self)
        if "event_owner" in self.roles:
            await self._notificar(MENSAJE_GUARDADO)
            return rx.redirect("/owner/events", replace=True)
        # Un admin sin `event_owner` no puede consultar Mis eventos: ve la confirmación aquí.
        self.mensaje = MENSAJE_GUARDADO
        return None

    @rx.event
    async def publicar(self):
        if self.publicando or self.publicado:
            return None
        principal, respuesta = await _principal_o_respuesta(self, ROLES_DETALLE)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        self.publicando = True
        self.errores = {}
        self.mensaje = ""
        self.alerta_publicacion = ""
        c = container_module.get_container()
        try:
            publicado = await asyncio.to_thread(
                uc.PublicarEvento(c.repositorio_eventos, reloj=c.reloj_publicacion, cache=c.cache_listado),
                principal,
                self.evento_id,
            )
        except PublicacionInvalida as exc:
            self.errores[exc.campo] = exc.mensaje
            self.alerta_publicacion = exc.mensaje
            self.mensaje = ""
            return None
        except EventoYaPublicado:
            self.publicado = True
            self.mensaje = MENSAJE_YA_PUBLICADO
            return None
        except EventoNoEncontrado:
            self.estado = "no_encontrado"
            self.mensaje = MENSAJE_NO_ENCONTRADO
            return None
        except SinPermiso:
            self.estado = "sin_permiso"
            return None
        except Exception:  # noqa: BLE001
            self.mensaje = MENSAJE_NO_DISPONIBLE
            return None
        finally:
            self.publicando = False
            # Ningún resultado deja la confirmación abierta: el aviso de error ocupa ese lugar.
            self.confirmando = False
        FormularioEventoState._desde_evento(self, publicado)
        FormularioEventoState._descartar_borrador(self)
        await c.notificador_sales.notificar_publicacion(publicado.id)
        self.confirmando = False
        self.alerta_publicacion = ""
        if "event_owner" in self.roles:
            await self._notificar(MENSAJE_PUBLICADO)
            return rx.redirect("/owner/events", replace=True)
        self.mensaje = MENSAJE_PUBLICADO
        return None

    @rx.event
    def abrir_confirmacion(self):
        if not self.publicado:
            self.alerta_publicacion = ""
            self.confirmando = True
        return None

    @rx.event
    def cerrar_confirmacion(self):
        self.confirmando = False
        return None

    @rx.event
    def cambiar_confirmacion(self, abierto: bool):
        # Cierre con Escape, clic afuera o la X: el diálogo controlado se cierra y el estado acompaña.
        if not abierto:
            self.confirmando = False
        return None

    @rx.event
    def cerrar_alerta_publicacion(self, abierto: bool = False):
        if not abierto:
            self.alerta_publicacion = ""
        return None

    @rx.event
    def cancelar(self):
        """Cancelar: vuelve a Mis eventos o pide confirmación si hay cambios sin guardar."""
        if self.hay_cambios:
            self.confirmando_descarte = True
            return None
        FormularioEventoState._descartar_borrador(self)
        return rx.redirect("/owner/events", replace=True)

    @rx.event
    def cerrar_confirmacion_descarte(self):
        self.confirmando_descarte = False
        return None

    @rx.event
    def cambiar_confirmacion_descarte(self, abierto: bool):
        if not abierto:
            self.confirmando_descarte = False
        return None

    @rx.event
    def descartar_cambios(self):
        """Descarta solo el estado no guardado; nunca escribe ni elimina el evento persistido."""
        self.confirmando_descarte = False
        FormularioEventoState._descartar_borrador(self, limpiar_campos=True)
        return rx.redirect("/owner/events", replace=True)

    @rx.event
    def descartar_borrador(self):
        """Cancelación explícita: elimina el borrador recuperado y vuelve a los datos persistidos."""
        FormularioEventoState._descartar_borrador(self, limpiar_campos=True)
        return None


def encabezado() -> rx.Component:
    """Logo con link a la entrada y, al final, el menú de usuario compartido.

    "Mis eventos", "Mis entradas" y la administración se ofrecen desde el menú (`platform/user-menu`),
    y el logo reemplaza a "Inicio" (`platform/navigation`).
    """
    return rx.el.header(logo_inicio(), menu_usuario(), class_name="tk-encabezado")


def _fila(evento: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(
            rx.link(
                evento["nombre"].to(str),
                href="/owner/events/" + evento["id"].to(str),
                class_name="tk-link",
            )
        ),
        rx.table.cell(evento["fecha_inicio"].to(str)),
        rx.table.cell(evento["hora_inicio"].to(str)),
        rx.table.cell(evento["lugar"].to(str)),
        rx.table.cell(
            rx.cond(
                evento["estado"].to(str) == "Borrador",
                rx.badge(
                    "Borrador",
                    color_scheme="amber",
                    variant="soft",
                    weight="bold",
                ),
                rx.text(evento["estado"].to(str)),
            )
        ),
    )


def _listado() -> rx.Component:
    return rx.vstack(
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    rx.table.column_header_cell("Evento"),
                    rx.table.column_header_cell("Fecha"),
                    rx.table.column_header_cell("Hora"),
                    rx.table.column_header_cell("Lugar"),
                    rx.table.column_header_cell("Estado"),
                )
            ),
            rx.table.body(rx.foreach(MisEventosState.eventos, _fila)),
            variant="surface",
            width="100%",
        ),
        rx.text("Total: ", MisEventosState.total, size="2", color="gray"),
        rx.hstack(
            rx.button(
                "Anterior",
                type="button",
                variant="outline",
                disabled=MisEventosState.page <= 1,
                loading=MisEventosState.estado == "cargando",
                on_click=MisEventosState.pagina_anterior,
            ),
            rx.text("Página ", MisEventosState.page, size="2"),
            rx.button(
                "Siguiente",
                type="button",
                variant="outline",
                disabled=MisEventosState.ultima_pagina,
                loading=MisEventosState.estado == "cargando",
                on_click=MisEventosState.pagina_siguiente,
            ),
            spacing="3",
        ),
        width="100%",
        spacing="3",
    )


def _estado_listado() -> rx.Component:
    return rx.cond(
        MisEventosState.estado == "cargando",
        rx.center(rx.spinner(size="3"), padding="3em"),
        rx.cond(
            MisEventosState.estado == "no_disponible",
            rx.center(rx.callout(MENSAJE_NO_DISPONIBLE, color_scheme="orange"), padding="3em"),
            rx.cond(
                MisEventosState.estado == "sin_permiso",
                rx.center(rx.callout(MENSAJE_SIN_PERMISO, color_scheme="amber"), padding="3em"),
                rx.cond(
                    MisEventosState.estado == "vacio",
                    rx.center(rx.callout(MENSAJE_VACIO, color_scheme="gray"), padding="3em"),
                    _listado(),
                ),
            ),
        ),
    )


def mis_eventos_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.vstack(
                rx.heading(TITULO_MIS_EVENTOS, size="7"),
                # Se oculta hasta resolver la sesión: un usuario sin `event_owner` nunca ve el alta.
                rx.cond(
                    MisEventosState.puede_crear_evento,
                    rx.link(rx.button("Nuevo evento", color_scheme="blue"), href="/owner/events/nuevo"),
                ),
                _aviso(MisEventosState.mensaje),
                _estado_listado(),
                spacing="4",
                width="100%",
                max_width="72em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )


def _aviso(mensaje) -> rx.Component:
    """Confirmación transitoria y compacta, legible sobre el tema oscuro."""
    return rx.cond(
        mensaje != "",
        rx.callout(
            mensaje,
            color_scheme="green",
            style={
                "backgroundColor": "#123b2d",
                "color": "#b8f5d6",
                "borderColor": "#4cc38a",
                "width": "auto",
                "maxWidth": "32em",
                "alignSelf": "flex-start",
            },
        ),
    )


def _aviso_borrador() -> rx.Component:
    """Aviso ámbar cuando el formulario se recuperó tras un envío interrumpido."""
    return rx.cond(
        FormularioEventoState.aviso_borrador != "",
        rx.callout(
            rx.hstack(
                rx.text(FormularioEventoState.aviso_borrador),
                rx.button(
                    "Descartar",
                    type="button",
                    variant="outline",
                    size="1",
                    on_click=FormularioEventoState.descartar_borrador,
                ),
                align="center",
                justify="between",
                width="100%",
                spacing="3",
            ),
            color_scheme="amber",
            width="100%",
        ),
    )


def _etiqueta(texto: str, para: str = "") -> rx.Component:
    props = {"html_for": para} if para else {}
    return rx.el.label(
        texto,
        style={"color": CONTENEDOR_TEXTO, "fontSize": "13px", "fontWeight": "500"},
        **props,
    )


def _ayuda(texto: str, id_elemento: str = "") -> rx.Component:
    props = {"id": id_elemento} if id_elemento else {}
    return rx.el.p(
        texto,
        style={"color": CONTENEDOR_AYUDA, "fontSize": "12px"},
        **props,
    )


def _campo(
    etiqueta: str,
    nombre: str,
    *,
    tipo: str = "text",
    valor: rx.Var | None = None,
    ayuda: str = "",
    placeholder: str = "",
    multilinea: bool = False,
) -> rx.Component:
    id_campo = f"evento-{nombre}"
    id_ayuda = f"ayuda-{nombre}"
    id_error = f"error-{nombre}"
    error = FormularioEventoState.errores.get(nombre, "")
    descrito_por = rx.cond(error != "", f"{id_ayuda} {id_error}", id_ayuda)
    comun = dict(
        id=id_campo,
        name=nombre,
        value=valor,
        placeholder=placeholder,
        required=True,
        on_change=lambda texto: FormularioEventoState.revalidar_campo(nombre, texto),
        aria_invalid=error != "",
        aria_describedby=descrito_por,
        width="100%",
        style={
            "backgroundColor": FORMULARIO_FONDO,
            "color": FORMULARIO_TEXTO,
            "colorScheme": "light",
            "borderWidth": "1px",
            "borderColor": rx.cond(error != "", FORMULARIO_ERROR, FORMULARIO_BORDE),
            "borderRadius": "8px",
            "minWidth": "0",
        },
    )
    control = rx.text_area(**comun) if multilinea else rx.input(type=tipo, **comun)
    return rx.vstack(
        _etiqueta(f"{etiqueta} *", para=id_campo),
        control,
        _ayuda(ayuda, id_elemento=id_ayuda),
        rx.cond(
            error != "",
            rx.el.p(
                error,
                id=id_error,
                style={"color": FORMULARIO_ERROR_TEXTO, "fontSize": "12px"},
            ),
        ),
        width="100%",
        spacing="1",
        style={"minWidth": "0"},
    )


def _selector_tipo() -> rx.Component:
    """Selector nativo del tipo, con los mismos atributos de accesibilidad que los demás campos."""
    nombre = "tipo"
    id_campo, id_ayuda, id_error = f"evento-{nombre}", f"ayuda-{nombre}", f"error-{nombre}"
    error = FormularioEventoState.errores.get(nombre, "")
    return rx.vstack(
        _etiqueta("Tipo de evento *", para=id_campo),
        rx.el.select(
            rx.el.option("Elegí un tipo", value=""),
            *[rx.el.option(etiqueta, value=valor) for valor, etiqueta in OPCIONES_TIPO],
            id=id_campo,
            name=nombre,
            value=FormularioEventoState.tipo,
            required=True,
            on_change=lambda valor: FormularioEventoState.revalidar_campo(nombre, valor),
            aria_invalid=error != "",
            aria_describedby=rx.cond(error != "", f"{id_ayuda} {id_error}", id_ayuda),
            style={
                "width": "100%",
                "height": "36px",
                "padding": "0 10px",
                "backgroundColor": FORMULARIO_FONDO,
                "color": FORMULARIO_TEXTO,
                "colorScheme": "light",
                "borderWidth": "1px",
                "borderStyle": "solid",
                "borderColor": rx.cond(error != "", FORMULARIO_ERROR, FORMULARIO_BORDE),
                "borderRadius": "8px",
                "minWidth": "0",
            },
        ),
        _ayuda(
            "Define el color y la etiqueta del evento en el catálogo. Es obligatorio para publicar.",
            id_elemento=id_ayuda,
        ),
        rx.cond(
            error != "",
            rx.el.p(error, id=id_error, style={"color": FORMULARIO_ERROR_TEXTO, "fontSize": "12px"}),
        ),
        width="100%",
        spacing="1",
        style={"minWidth": "0"},
    )


SECTOR_FONDO = "#10151d"


def _campo_sector(
    etiqueta: str,
    indice: rx.Var,
    campo: str,
    sector: rx.Var,
    *,
    tipo: str = "text",
    ayuda: str = "",
    placeholder: str = "",
    deshabilitado: bool = False,
) -> rx.Component:
    id_campo = "evento-sector-" + indice.to_string() + "-" + campo
    id_ayuda = "ayuda-sector-" + indice.to_string() + "-" + campo
    return rx.vstack(
        rx.el.label(
            f"{etiqueta} *",
            html_for=id_campo,
            style={"color": CONTENEDOR_TEXTO, "fontSize": "13px", "fontWeight": "500"},
        ),
        rx.input(
            id=id_campo,
            name=id_campo,
            type=tipo,
            value=sector[campo].to(str),
            placeholder=placeholder,
            required=True,
            disabled=deshabilitado,
            on_change=lambda texto: FormularioEventoState.actualizar_sector(indice, campo, texto),
            width="100%",
            style={
                "backgroundColor": "#eef2f7" if deshabilitado else FORMULARIO_FONDO,
                "color": FORMULARIO_TEXTO,
                "& input:disabled": {
                    "color": FORMULARIO_TEXTO,
                    "WebkitTextFillColor": FORMULARIO_TEXTO,
                    "backgroundColor": "#b0b6c0",
                },
                "colorScheme": "light",
                "borderWidth": "1px",
                "borderColor": FORMULARIO_BORDE,
                "borderRadius": "8px",
                "opacity": "0.9" if deshabilitado else "1",
                "minWidth": "0",
            },
        ),
        rx.el.p(
            ayuda,
            id=id_ayuda,
            style={"color": CONTENEDOR_AYUDA, "fontSize": "12px"},
        )
        if ayuda
        else rx.fragment(),
        width="100%",
        spacing="1",
        style={"minWidth": "0"},
    )


def _selector_tipo_sector(indice: rx.Var, sector: rx.Var) -> rx.Component:
    id_campo = "evento-sector-" + indice.to_string() + "-tipo"
    id_ayuda = "ayuda-sector-" + indice.to_string() + "-tipo"
    return rx.vstack(
        rx.el.label(
            "Tipo de sector *",
            html_for=id_campo,
            style={"color": CONTENEDOR_TEXTO, "fontSize": "13px", "fontWeight": "500"},
        ),
        rx.el.select(
            rx.el.option("Numerado", value="numerado"),
            rx.el.option("General", value="general"),
            id=id_campo,
            name=id_campo,
            value=rx.cond(sector["es_numerado"].to(bool), "numerado", "general"),
            required=True,
            on_change=lambda valor: FormularioEventoState.actualizar_sector(indice, "es_numerado", valor),
            style={
                "width": "100%",
                "height": "36px",
                "padding": "0 10px",
                "backgroundColor": FORMULARIO_FONDO,
                "color": FORMULARIO_TEXTO,
                "colorScheme": "light",
                "borderWidth": "1px",
                "borderStyle": "solid",
                "borderColor": FORMULARIO_BORDE,
                "borderRadius": "8px",
                "minWidth": "0",
            },
        ),
        rx.el.p(
            "Los sectores numerados tienen butacas; los generales no.",
            id=id_ayuda,
            style={"color": CONTENEDOR_AYUDA, "fontSize": "12px"},
        ),
        width="100%",
        spacing="1",
        style={"minWidth": "0"},
    )


def _asiento_preview(numero: rx.Var) -> rx.Component:
    etiqueta = numero.to(int).to_string()
    return rx.box(
        rx.text(etiqueta, size="1"),
        title="Butaca " + etiqueta,
        style={
            "minWidth": "26px",
            "padding": "2px 4px",
            "textAlign": "center",
            "borderRadius": "4px",
            "backgroundColor": "#263042",
            "color": CONTENEDOR_TEXTO,
            "fontSize": "11px",
        },
    )


def _fila_preview(fila: rx.Var) -> rx.Component:
    fila = fila.to(dict)
    return rx.hstack(
        rx.text(fila["fila"].to(str), size="2", width="2em", style={"fontWeight": "600"}),
        rx.hstack(rx.foreach(fila["asientos"].to(list), _asiento_preview), spacing="1", wrap="wrap"),
        spacing="2",
        align="center",
        width="100%",
    )


def _preview_sector(sector: rx.Var) -> rx.Component:
    """Previsualización informativa: primeras 3 filas, sin selector de butacas."""
    return rx.cond(
        sector["es_numerado"].to(bool) & (sector["cantidad_asientos"].to(int) > 0),
        rx.vstack(
            rx.text("Así se verán las butacas", size="2", style={"fontWeight": "600"}),
            rx.vstack(rx.foreach(sector["filas"].to(list), _fila_preview), spacing="1", width="100%"),
            rx.text(
                "Filas: ",
                sector["cantidad_filas"].to(int).to_string(),
                " · Asientos: ",
                sector["cantidad_asientos"].to(int).to_string(),
                size="2",
                style={"color": CONTENEDOR_AYUDA},
            ),
            rx.cond(
                sector["filas_adicionales"].to(int) > 0,
                rx.text(
                    "Se muestran las primeras 3 filas; quedan ",
                    sector["filas_adicionales"].to(int).to_string(),
                    " filas adicionales sin representar.",
                    size="1",
                    style={"color": CONTENEDOR_AYUDA},
                ),
            ),
            spacing="2",
            width="100%",
            style={
                "backgroundColor": SECTOR_FONDO,
                "border": f"1px solid {CONTENEDOR_BORDE}",
                "borderRadius": "8px",
                "padding": "10px",
            },
        ),
    )


def _grilla(*hijos: rx.Component, minimo: str = "14em") -> rx.Component:
    """Grilla adaptable: columnas proporcionales sin desbordes y una sola columna en móvil."""
    return rx.grid(
        *hijos,
        columns=f"repeat(auto-fit, minmax({minimo}, 1fr))",
        spacing="3",
        width="100%",
        align="start",
    )


def _sector_editor(sector: rx.Var, indice: rx.Var) -> rx.Component:
    sector = sector.to(dict)
    return rx.vstack(
        rx.hstack(
            rx.text("Sector ", indice + 1, size="2", style={"fontWeight": "600"}),
            rx.spacer(),
            rx.button(
                "Eliminar",
                type="button",
                variant="outline",
                color_scheme="red",
                size="1",
                on_click=FormularioEventoState.eliminar_sector(indice),
            ),
            width="100%",
            align="center",
        ),
        _grilla(
            _campo_sector(
                "Nombre",
                indice,
                "nombre",
                sector,
                ayuda="Nombre de la zona, por ejemplo VIP, Platea o Campo.",
            ),
            _selector_tipo_sector(indice, sector),
            _campo_sector(
                "Capacidad",
                indice,
                "capacidad",
                sector,
                tipo="number",
                ayuda="Cantidad de butacas o lugares disponibles.",
            ),
            _campo_sector(
                "Precio",
                indice,
                "precio",
                sector,
                tipo="number",
                ayuda="Precio en pesos argentinos.",
            ),
            rx.cond(
                sector["es_numerado"].to(bool),
                _campo_sector(
                    "Asientos por fila",
                    indice,
                    "asientos_por_fila",
                    sector,
                    tipo="number",
                    ayuda="Cantidad de butacas por fila, entre 1 y 100.",
                ),
            ),
        ),
        _preview_sector(sector),
        rx.cond(
            sector["error"].to(str) != "",
            rx.el.p(
                sector["error"].to(str),
                style={"color": FORMULARIO_ERROR_TEXTO, "fontSize": "12px"},
            ),
        ),
        spacing="3",
        width="100%",
        style={
            "backgroundColor": SECTOR_FONDO,
            "border": f"1px solid {CONTENEDOR_BORDE}",
            "borderRadius": "10px",
            "padding": "1em",
            "minWidth": "0",
        },
    )


def _sector_lectura(sector: rx.Var) -> rx.Component:
    sector = sector.to(dict)
    return rx.vstack(
        rx.hstack(
            rx.text(sector["nombre"].to(str), style={"fontWeight": "600"}),
            rx.badge(rx.cond(sector["es_numerado"].to(bool), "Numerado", "General"), variant="soft"),
            justify="between",
            width="100%",
        ),
        rx.text("Capacidad: ", sector["capacidad"].to(str), size="2"),
        rx.text("Precio: $", sector["precio"].to(str), size="2"),
        rx.cond(
            sector["es_numerado"].to(bool),
            rx.text(
                "Filas: ",
                sector["cantidad_filas"].to(int).to_string(),
                " · Asientos: ",
                sector["cantidad_asientos"].to(int).to_string(),
                size="2",
            ),
        ),
        _preview_sector(sector),
        spacing="1",
        width="100%",
        style={
            "backgroundColor": SECTOR_FONDO,
            "border": f"1px solid {CONTENEDOR_BORDE}",
            "borderRadius": "10px",
            "padding": "10px",
        },
    )


def _seccion_sectores_editable() -> rx.Component:
    return rx.vstack(
        _etiqueta(SECCION_SECTORES),
        _ayuda(AYUDA_SECTORES),
        rx.cond(
            FormularioEventoState.tiene_sectores,
            rx.foreach(FormularioEventoState.sectores, _sector_editor),
            rx.callout("Todavía no agregaste sectores.", color_scheme="gray"),
        ),
        rx.button(
            "Agregar sector",
            type="button",
            variant="outline",
            on_click=FormularioEventoState.agregar_sector,
        ),
        rx.cond(
            FormularioEventoState.errores.get("sectores", "") != "",
            rx.el.p(
                FormularioEventoState.errores.get("sectores", ""),
                style={"color": FORMULARIO_ERROR_TEXTO, "fontSize": "12px"},
            ),
        ),
        spacing="3",
        width="100%",
    )


def _seccion_sectores_lectura() -> rx.Component:
    return rx.vstack(
        _etiqueta(SECCION_SECTORES),
        _ayuda("La configuración comercial no se puede modificar desde esta vista."),
        rx.cond(
            FormularioEventoState.tiene_sectores,
            rx.foreach(FormularioEventoState.sectores, _sector_lectura),
            rx.text("Este evento no tiene sectores.", size="2", style={"color": CONTENEDOR_AYUDA}),
        ),
        spacing="3",
        width="100%",
    )


def _formulario(on_submit) -> rx.Component:
    """Formulario compartido: el alta pasa `crear` y la edición pasa `guardar`."""
    return rx.vstack(
        rx.el.style(CSS_AUTOFILL),
        _aviso_borrador(),
        _aviso(FormularioEventoState.mensaje),
        rx.form(
            rx.vstack(
                _ayuda(LEGENDA_OBLIGATORIOS),
                _campo(
                    "Nombre",
                    "nombre",
                    valor=FormularioEventoState.nombre,
                    ayuda="Nombre del evento tal como aparecerá en el catálogo.",
                ),
                _campo(
                    "Descripción",
                    "descripcion",
                    valor=FormularioEventoState.descripcion,
                    ayuda="Contá de qué se trata el evento; podés usar varias líneas.",
                    multilinea=True,
                ),
                _grilla(
                    _selector_tipo(),
                    _campo(
                        "Lugar",
                        "lugar",
                        valor=FormularioEventoState.lugar,
                        ayuda="Nombre del lugar donde se realiza el evento.",
                    ),
                    minimo="18em",
                ),
                _campo(
                    "Dirección",
                    "direccion",
                    valor=FormularioEventoState.direccion,
                    ayuda="Dirección completa, con número y ciudad.",
                ),
                _grilla(
                    _campo(
                        "Ciudad",
                        "ciudad",
                        valor=FormularioEventoState.ciudad,
                        ayuda="Localidad del evento (opcional).",
                    ),
                    _campo(
                        "Provincia",
                        "provincia",
                        valor=FormularioEventoState.provincia,
                        ayuda="Provincia del evento (opcional).",
                    ),
                    minimo="18em",
                ),
                _grilla(
                    _campo(
                        "Fecha de inicio",
                        "fecha_inicio",
                        tipo="date",
                        valor=FormularioEventoState.fecha_inicio,
                        ayuda="Elegí la fecha en el calendario.",
                    ),
                    _campo(
                        "Hora de inicio",
                        "hora_inicio",
                        tipo="time",
                        valor=FormularioEventoState.hora_inicio,
                        ayuda="Elegí la hora local del evento.",
                    ),
                ),
                _campo(
                    "Inicio de la venta",
                    "inicio_venta",
                    tipo="datetime-local",
                    valor=FormularioEventoState.inicio_venta,
                    ayuda=AYUDA_VENTA,
                ),
                _grilla(
                    _campo(
                        "Fecha de fin",
                        "fecha_fin",
                        tipo="date",
                        valor=FormularioEventoState.fecha_fin,
                        ayuda="Elegí la fecha en que termina el evento.",
                    ),
                    _campo(
                        "Hora de fin",
                        "hora_fin",
                        tipo="time",
                        valor=FormularioEventoState.hora_fin,
                        ayuda="Elegí la hora local de fin; debe ser posterior al inicio.",
                    ),
                ),
                rx.cond(
                    FormularioEventoState.puede_editar_sectores,
                    _seccion_sectores_editable(),
                    _seccion_sectores_lectura(),
                ),
                # Sin autorización resuelta no se ofrecen acciones de edición ni de publicación.
                rx.cond(
                    FormularioEventoState.es_owner | FormularioEventoState.es_admin,
                    rx.hstack(
                        rx.button(
                            "Cancelar",
                            type="button",
                            variant="outline",
                            disabled=FormularioEventoState.guardando | FormularioEventoState.publicando,
                            on_click=FormularioEventoState.cancelar,
                        ),
                        rx.button(
                            rx.cond(FormularioEventoState.modo == "nuevo", "Guardar borrador", "Guardar cambios"),
                            type="submit",
                            color_scheme="blue",
                            loading=FormularioEventoState.guardando,
                            disabled=FormularioEventoState.guardando
                            | FormularioEventoState.publicando
                            | FormularioEventoState.publicado,
                        ),
                        rx.cond(
                            FormularioEventoState.modo == "detalle",
                            rx.button(
                                "Publicar evento",
                                type="button",
                                color_scheme="green",
                                disabled=FormularioEventoState.publicado | FormularioEventoState.guardando,
                                on_click=FormularioEventoState.abrir_confirmacion,
                            ),
                        ),
                        spacing="3",
                        wrap="wrap",
                        width="100%",
                    ),
                ),
                width="100%",
                spacing="4",
            ),
            on_submit=on_submit,
            no_validate=True,
            width="100%",
        ),
        width="100%",
        spacing="4",
        style={
            "backgroundColor": CONTENEDOR_FONDO,
            "color": CONTENEDOR_TEXTO,
            "border": f"1px solid {CONTENEDOR_BORDE}",
            "borderRadius": "12px",
            "padding": "1.5em",
        },
    )


def _detalle_solo_lectura() -> rx.Component:
    """Un publicado se consulta como texto: sin inputs deshabilitados ni owner_id expuesto."""
    return rx.vstack(
        rx.hstack(
            rx.text("Estado: ", FormularioEventoState.etiqueta_estado, size="2"),
            rx.cond(
                FormularioEventoState.es_owner,
                rx.link(rx.button(VOLVER_MIS_EVENTOS, variant="outline"), href="/owner/events"),
                rx.link(rx.button("Volver al catálogo", variant="outline"), href="/events"),
            ),
            justify="between",
            width="100%",
        ),
        _etiqueta("Tipo de evento"),
        rx.text(FormularioEventoState.etiqueta_tipo),
        _etiqueta("Descripción"),
        rx.text(FormularioEventoState.descripcion, white_space="pre-wrap"),
        _etiqueta("Lugar"),
        rx.text(FormularioEventoState.lugar),
        _etiqueta("Dirección"),
        rx.text(FormularioEventoState.direccion),
        _etiqueta("Fecha y hora de inicio"),
        rx.text(FormularioEventoState.fecha_inicio, " · ", FormularioEventoState.hora_inicio),
        _etiqueta("Fecha y hora de fin"),
        rx.cond(
            FormularioEventoState.fecha_fin != "",
            rx.text(FormularioEventoState.fecha_fin, " · ", FormularioEventoState.hora_fin),
            rx.text("Sin fin definido", style={"color": CONTENEDOR_AYUDA}),
        ),
        _etiqueta("Inicio de la venta"),
        rx.text(FormularioEventoState.inicio_venta),
        _seccion_sectores_lectura(),
        width="100%",
        spacing="2",
        style={
            "backgroundColor": CONTENEDOR_FONDO,
            "color": CONTENEDOR_TEXTO,
            "border": f"1px solid {CONTENEDOR_BORDE}",
            "borderRadius": "12px",
            "padding": "1.5em",
        },
    )


ESTILO_MODAL_CONTENIDO = {
    "width": "calc(100vw - 2em)",
    "maxWidth": "30em",
    "padding": "1.5em",
    "backgroundColor": CONTENEDOR_FONDO,
    "border": f"1px solid {CONTENEDOR_BORDE}",
    "borderRadius": "12px",
    "color": CONTENEDOR_TEXTO,
}
ESTILO_TITULO_MODAL = {"fontSize": "18px", "fontWeight": "600", "color": CONTENEDOR_TEXTO}
ESTILO_TEXTO_MODAL = {"color": CONTENEDOR_TEXTO, "fontSize": "14px", "lineHeight": "1.5"}


def _dialogo(titulo, descripcion, acciones, *, abierto, al_cerrar) -> rx.Component:
    """Diálogo con dimensiones, espaciado, contraste y jerarquía comunes."""
    return rx.dialog.root(
        rx.dialog.content(
            rx.vstack(
                rx.dialog.title(titulo, style=ESTILO_TITULO_MODAL),
                rx.dialog.description(descripcion, style=ESTILO_TEXTO_MODAL),
                rx.hstack(acciones, spacing="3", justify="end", width="100%", wrap="wrap"),
                spacing="4",
                width="100%",
                align="start",
            ),
            style=ESTILO_MODAL_CONTENIDO,
        ),
        open=abierto,
        on_open_change=al_cerrar,
    )


def _confirmacion_publicacion() -> rx.Component:
    # Una sola descripción con elementos inline: el nombre en negrita, el aviso del catálogo
    # público y, en otra línea, la advertencia de que la configuración comercial queda fija.
    descripcion = rx.fragment(
        rx.el.strong(FormularioEventoState.nombre),
        AVISO_CATALOGO_PUBLICO,
        rx.el.br(),
        AVISO_INMUTABLE,
    )
    return _dialogo(
        TITULO_PUBLICACION,
        descripcion,
        (
            rx.button("Cancelar", variant="outline", on_click=FormularioEventoState.cerrar_confirmacion),
            rx.button(
                "Publicar evento",
                color_scheme="green",
                loading=FormularioEventoState.publicando,
                disabled=FormularioEventoState.publicando,
                on_click=FormularioEventoState.publicar,
            ),
        ),
        abierto=FormularioEventoState.confirmando,
        al_cerrar=FormularioEventoState.cambiar_confirmacion,
    )


def _confirmacion_descarte() -> rx.Component:
    return _dialogo(
        TITULO_DESCARTE,
        MENSAJE_DESCARTE,
        (
            rx.button(
                BOTON_SEGUIR_EDITANDO,
                variant="outline",
                on_click=FormularioEventoState.cerrar_confirmacion_descarte,
            ),
            rx.button(
                BOTON_DESCARTAR_CAMBIOS,
                color_scheme="red",
                on_click=FormularioEventoState.descartar_cambios,
            ),
        ),
        abierto=FormularioEventoState.confirmando_descarte,
        al_cerrar=FormularioEventoState.cambiar_confirmacion_descarte,
    )


def _alerta_publicacion() -> rx.Component:
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.vstack(
                rx.alert_dialog.title(TITULO_ERROR_PUBLICACION, style=ESTILO_TITULO_MODAL),
                rx.alert_dialog.description(
                    FormularioEventoState.alerta_publicacion,
                    style=ESTILO_TEXTO_MODAL,
                ),
                rx.hstack(
                    rx.alert_dialog.cancel(rx.button(BOTON_ACEPTAR, color_scheme="red")),
                    justify="end",
                    width="100%",
                ),
                spacing="4",
                width="100%",
                align="start",
            ),
            style=ESTILO_MODAL_CONTENIDO,
        ),
        open=FormularioEventoState.alerta_publicacion != "",
        on_open_change=FormularioEventoState.cerrar_alerta_publicacion,
    )


def _estado_formulario(on_submit) -> rx.Component:
    return rx.cond(
        FormularioEventoState.estado == "cargando",
        rx.center(rx.spinner(size="3"), padding="3em"),
        rx.cond(
            FormularioEventoState.estado == "no_disponible",
            rx.center(rx.callout(MENSAJE_NO_DISPONIBLE, color_scheme="orange"), padding="3em"),
            rx.cond(
                FormularioEventoState.estado == "sin_permiso",
                rx.center(rx.callout(MENSAJE_SIN_PERMISO, color_scheme="amber"), padding="3em"),
                rx.cond(
                    FormularioEventoState.estado == "no_encontrado",
                    rx.center(rx.callout(MENSAJE_NO_ENCONTRADO, color_scheme="gray"), padding="3em"),
                    rx.cond(
                        FormularioEventoState.publicado,
                        rx.vstack(
                            _aviso(FormularioEventoState.mensaje),
                            _detalle_solo_lectura(),
                            width="100%",
                            spacing="4",
                        ),
                        rx.vstack(
                            _formulario(on_submit),
                            _confirmacion_publicacion(),
                            _confirmacion_descarte(),
                            _alerta_publicacion(),
                            width="100%",
                            spacing="4",
                        ),
                    ),
                ),
            ),
        ),
    )


def _pagina_formulario(titulo: str, on_submit) -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.vstack(
                rx.heading(titulo, size="7"),
                _estado_formulario(on_submit),
                spacing="4",
                width="100%",
                max_width="44em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )


def nuevo_evento_page() -> rx.Component:
    return _pagina_formulario(TITULO_NUEVO, FormularioEventoState.crear)


def detalle_evento_page() -> rx.Component:
    return _pagina_formulario(TITULO_DETALLE, FormularioEventoState.guardar)
