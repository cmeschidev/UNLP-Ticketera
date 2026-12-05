"""Páginas de gestión del organizador: mis eventos, alta, detalle, edición y publicación.

Las tres páginas resuelven la sesión con `resolve_page_session` (como `/`) y vuelven a autorizar en
cada handler que muta. Los casos de uso se invocan directamente del contenedor con `asyncio.to_thread`:
no hay llamadas HTTP internas a la API de `catalog`, ni a Sales ni a Payments. Los errores se muestran
como avisos genéricos o por campo; el detalle del fallo nunca llega a la interfaz.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time
from urllib.parse import urlsplit

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.application.errors import SinPermiso
from catalog.domain.errors import DatoInvalido, EventoNoEncontrado, EventoYaPublicado, PublicacionInvalida
from catalog.domain.evento import (
    DESCRIPCION_MAX,
    DIRECCION_MAX,
    LUGAR_MAX,
    MENSAJE_VENTA_ANTERIOR,
    NOMBRE_MAX,
    ZONA_REFERENCIA,
    DatosEdicionEvento,
    Evento,
    inicio_utc_de,
    normalizar_texto_obligatorio,
    validar_tipo,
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
    "fecha_inicio",
    "hora_inicio",
    "inicio_venta",
    "tipo",
)
MENSAJE_TIPO_FALTANTE = "Elegí el tipo del evento"
OPCIONES_TIPO = tuple((tipo.value, color.etiqueta) for tipo, color in COLORES_TIPO.items())


def _campos_del_formulario(form_data: dict) -> dict[str, str]:
    """Copia los ocho campos del submit, incluidos los valores de autofill.

    El navegador autocompleta sin disparar `on_change`, así que el estado puede no reflejar
    lo enviado: el borrador se toma siempre de `form_data`.
    """
    return {campo: "" if form_data.get(campo) is None else str(form_data.get(campo)) for campo in CAMPOS_FORMULARIO}


def _validar_formulario(form_data: dict) -> tuple[DatosEdicionEvento | None, dict[str, str]]:
    """Valida los ocho campos y devuelve *todos* los errores, no solo el primero.

    `inicio_venta` llega como `datetime-local` (sin zona); se interpreta en la zona de referencia
    del proyecto para que el dominio reciba siempre un valor consciente de la zona horaria.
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


def _sincronizar_campos(state, form_data: dict) -> None:
    """Conserva lo ingresado en el estado para conservar los valores tras un error."""
    for campo in CAMPOS_FORMULARIO:
        valor = form_data.get(campo)
        setattr(state, campo, str(valor) if valor is not None else "")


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
    if principal is not None:
        state.roles = sorted(principal.roles)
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
    def ultima_pagina(self) -> bool:
        return self.page * uc.TAMANIO_POR_DEFECTO >= self.total

    @rx.event
    async def on_load(self):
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
    fecha_inicio: str = ""
    hora_inicio: str = ""
    inicio_venta: str = ""
    tipo: str = ""
    owner_id: str = ""
    publicado: bool = False
    errores: dict[str, str] = {}
    mensaje: str = ""
    guardando: bool = False
    publicando: bool = False
    confirmando: bool = False
    roles: list[str] = []
    aviso_borrador: str = ""  # aviso ámbar visible al recuperar un borrador
    # Borrador backend-only: nunca se hidrata al cliente. Se liga al usuario autorizado y a
    # la operación concreta (alta o detalle:<id>) para no reetiquetar datos de otra sesión.
    _borrador: dict = {}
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

    def _limpiar_formulario(self) -> None:
        self.evento_id = ""
        self.nombre = ""
        self.descripcion = ""
        self.lugar = ""
        self.direccion = ""
        self.fecha_inicio = ""
        self.hora_inicio = ""
        self.inicio_venta = ""
        self.tipo = ""
        self.owner_id = ""
        self.publicado = False
        self.errores = {}
        self.mensaje = ""
        self.aviso_borrador = ""
        self.guardando = False
        self.publicando = False
        self.confirmando = False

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
        self._borrador = {}
        self.errores = {}
        self.mensaje = ""
        self.aviso_borrador = AVISO_BORRADOR_RECUPERADO
        return True

    def _descartar_borrador(self, *, limpiar_campos: bool = False) -> None:
        self._borrador = {}
        self.aviso_borrador = ""
        if limpiar_campos and not self.publicado:
            for campo in CAMPOS_FORMULARIO:
                setattr(self, campo, "")
            self.errores = {}

    def _desde_evento(self, evento: Evento) -> None:
        self.evento_id = evento.id
        self.nombre = evento.nombre
        self.descripcion = evento.descripcion or ""
        self.lugar = evento.lugar
        self.direccion = evento.direccion or ""
        self.fecha_inicio = str(evento.fecha_inicio)
        self.hora_inicio = evento.hora_inicio.strftime("%H:%M")
        self.inicio_venta = evento.inicio_venta.astimezone(ZONA_REFERENCIA).strftime("%Y-%m-%dT%H:%M")
        self.tipo = "" if evento.tipo is None else evento.tipo.value
        self.owner_id = evento.owner_id
        self.publicado = evento.publicado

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
        if campo in {"fecha_inicio", "hora_inicio", "inicio_venta"} or "inicio_venta" in anterior:
            if "inicio_venta" in errores:
                self.errores["inicio_venta"] = errores["inicio_venta"]
            else:
                self.errores.pop("inicio_venta", None)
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
        self.guardando = True
        self.errores = {}
        self.mensaje = ""
        c = container_module.get_container()
        try:
            await asyncio.to_thread(uc.CrearEvento(c.repositorio_eventos), principal, datos)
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
        self.guardando = True
        self.errores = {}
        self.mensaje = ""
        c = container_module.get_container()
        try:
            guardado = await asyncio.to_thread(uc.EditarEvento(c.repositorio_eventos), principal, self.evento_id, datos)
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
        c = container_module.get_container()
        try:
            publicado = await asyncio.to_thread(
                uc.PublicarEvento(c.repositorio_eventos, reloj=c.reloj_publicacion),
                principal,
                self.evento_id,
            )
        except PublicacionInvalida as exc:
            self.errores[exc.campo] = exc.mensaje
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
        FormularioEventoState._desde_evento(self, publicado)
        FormularioEventoState._descartar_borrador(self)
        self.confirmando = False
        if "event_owner" in self.roles:
            await self._notificar(MENSAJE_PUBLICADO)
            return rx.redirect("/owner/events", replace=True)
        self.mensaje = MENSAJE_PUBLICADO
        return None

    @rx.event
    def abrir_confirmacion(self):
        if not self.publicado:
            self.confirmando = True
        return None

    @rx.event
    def cerrar_confirmacion(self):
        self.confirmando = False
        return None

    @rx.event
    def descartar_borrador(self):
        """Cancelación explícita: elimina el borrador recuperado y vacía el formulario."""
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
        rx.table.cell(evento["estado"].to(str)),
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
                rx.link(rx.button("Nuevo evento", color_scheme="blue"), href="/owner/events/nuevo"),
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
    """Confirmación transitoria, legible sobre el tema oscuro."""
    return rx.cond(
        mensaje != "",
        rx.callout(
            mensaje,
            color_scheme="green",
            width="100%",
            style={
                "backgroundColor": "#123b2d",
                "color": "#b8f5d6",
                "borderColor": "#4cc38a",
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
    )


def _formulario(on_submit) -> rx.Component:
    """Formulario compartido: el alta pasa `crear` y la edición pasa `guardar`."""
    return rx.vstack(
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
                    placeholder="Ej.: Concierto de primavera",
                ),
                _campo(
                    "Descripción",
                    "descripcion",
                    valor=FormularioEventoState.descripcion,
                    ayuda="Contá de qué se trata el evento; podés usar varias líneas.",
                    placeholder="Ej.: Una noche de jazz en el teatro",
                    multilinea=True,
                ),
                _selector_tipo(),
                _campo(
                    "Lugar",
                    "lugar",
                    valor=FormularioEventoState.lugar,
                    ayuda="Nombre del lugar donde se realiza el evento.",
                    placeholder="Ej.: Teatro Argentino",
                ),
                _campo(
                    "Dirección",
                    "direccion",
                    valor=FormularioEventoState.direccion,
                    ayuda="Dirección completa, con número y ciudad.",
                    placeholder="Ej.: Av. Colón 1234, La Plata",
                ),
                _campo(
                    "Fecha de inicio",
                    "fecha_inicio",
                    tipo="date",
                    valor=FormularioEventoState.fecha_inicio,
                    ayuda="Elegí la fecha en el calendario.",
                    placeholder="2027-12-15",
                ),
                _campo(
                    "Hora de inicio",
                    "hora_inicio",
                    tipo="time",
                    valor=FormularioEventoState.hora_inicio,
                    ayuda="Elegí la hora local del evento.",
                    placeholder="20:00",
                ),
                _campo(
                    "Inicio de la venta",
                    "inicio_venta",
                    tipo="datetime-local",
                    valor=FormularioEventoState.inicio_venta,
                    ayuda=AYUDA_VENTA,
                    placeholder="2027-11-01T12:30",
                ),
                rx.hstack(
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
        _etiqueta("Inicio de la venta"),
        rx.text(FormularioEventoState.inicio_venta),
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


def _confirmacion_publicacion() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("¿Publicar evento?"),
            rx.dialog.description(
                FormularioEventoState.nombre,
                " estará disponible en el catálogo público",
            ),
            rx.hstack(
                rx.button("Cancelar", variant="outline", on_click=FormularioEventoState.cerrar_confirmacion),
                rx.button(
                    "Publicar evento",
                    color_scheme="green",
                    loading=FormularioEventoState.publicando,
                    disabled=FormularioEventoState.publicando,
                    on_click=FormularioEventoState.publicar,
                ),
                spacing="3",
            ),
        ),
        open=FormularioEventoState.confirmando,
        on_open_change=FormularioEventoState.cerrar_confirmacion,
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
                max_width="52em",
            ),
            padding="2em 1em",
        ),
        class_name="tk-pagina",
    )


def nuevo_evento_page() -> rx.Component:
    return _pagina_formulario(TITULO_NUEVO, FormularioEventoState.crear)


def detalle_evento_page() -> rx.Component:
    return _pagina_formulario(TITULO_DETALLE, FormularioEventoState.guardar)
