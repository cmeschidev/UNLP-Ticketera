# Design

## Context

- `etapa1-sales-checkout` dejó la tabla `ticket` (con `UNIQUE(codigo_ticket)` y `usuario_id`), el
  puerto `LecturaDeCompras` con su implementación `SqlLecturaCompras` (`tickets_de_orden`,
  `tickets_de_usuario`, sobre la consulta `_select_tickets()` que une ticket, ítem, sector, asiento
  y evento), el caso de uso `ConsultarTickets`, el router de compras con `TicketOut` y las páginas
  `/compra/[orden_id]` y `/mis-entradas`.
- El `RequestLogMiddleware` de `ticketera-logging` registra en cada solicitud el path crudo
  (`path`) y, si existe, la plantilla de la ruta (`route`). Un código en la URL quedaría en la
  bitácora. No registra el cuerpo de la solicitud.
- Las páginas de sales resuelven la sesión con `resolve_page_session` y llaman a los casos de uso en
  el proceso (sin HTTP), con el `user_id` del token.
- Ver proposal.md para el motivo y el alcance.

## Goals / Non-Goals

**Goals:**
- Consultar una entrada por su código público con el mismo control de acceso que órdenes y
  reservas: dueño o `admin`, y 404 indistinguible para lo ajeno.
- No agregar tablas ni migraciones: reutilizar el modelo de lectura existente.

**Non-Goals:**
- Documento, QR, notificación y control de ingreso (Etapa III, modelo de datos §11.10).
- Cambiar el estado de un ticket (cancelar, devolver).
- Caché (D6).

## Microservicios, bounded contexts y agregados

| Servicio | Rol en este change |
|---|---|
| **sales** (Ventas) | Único servicio que se modifica: consulta y página del detalle de un ticket. |
| **identity** | Sin cambios: emite el JWT del cliente; sales lo valida con el JWKS. |
| **catalog** / **payments** | No intervienen. |

No hay agregados ni eventos de dominio nuevos: la consulta lee la entidad `Ticket` (emitida por el
agregado `Orden` al confirmarse la compra) a través del modelo de lectura `TicketVista`. Error de
dominio nuevo: `TicketNoEncontrado` (`TICKET_NOT_FOUND`).

## Decisions

### D1. Lectura por código en el modelo de lectura existente
- `TicketVista` suma `usuario_id` (para decidir el acceso) y `evento_finaliza_en` (para la página),
  con valores por defecto para no romper a quienes ya lo construyen.
- `LecturaDeCompras.ticket_por_codigo(codigo: uuid.UUID) -> TicketVista | None`, implementado en
  `SqlLecturaCompras` como `_select_tickets().where(TicketRow.codigo_ticket == codigo)`, sobre el
  índice único existente. La misma consulta sirve para la API y la página.
- **Alternativa descartada:** una consulta propia para el detalle. Duplicaría los joins y el mapeo
  de `_select_tickets()`.

### D2. Control de acceso: dueño o `admin`, 404 indistinguible
- `ConsultarTickets.por_codigo(codigo, usuario_id, es_admin)` lanza `TicketNoEncontrado` si no
  existe o si `ticket.usuario_id != usuario_id` y el usuario no es `admin`. El mensaje no incluye el
  código, así que la respuesta de un ticket ajeno es idéntica a la de uno inexistente.
- Motivo: el código es el identificador público de la entrada y en la Etapa III va a ser el
  contenido del QR (un portador). Confirmar que un código existe a quien no es su dueño facilitaría
  adivinarlos o reutilizar uno ajeno.
- La API y la página comparten el caso de uso, así que tienen el mismo criterio.

### D3. API: el código va en el cuerpo, no en la URL
**`POST /api/v1/tickets/consulta`**, con tag `tickets` y la dependencia `current_user`, y el cuerpo
`ConsultaTicketIn {codigo_ticket: uuid.UUID}`. Pydantic valida el UUID, así que un cuerpo sin código
o con un código inválido responde 422 antes de llegar al caso de uso.

| Código | Cuerpo |
|---|---|
| 200 | `TicketDetalleOut` + `Cache-Control: no-store` |
| 401 / 403 | `AuthErrorDetail` (sin token / token de servicio u origen no permitido) |
| 404 | `ErrorOut {code: TICKET_NOT_FOUND}`: inexistente **o de otro usuario**, sin el código en el detalle |
| 422 | cuerpo sin `codigo_ticket` o con un valor que no es UUID |

`TicketDetalleOut` extiende `TicketOut` con `evento_finaliza_en`. No expone el id interno ni el
`usuario_id`.

- **Por qué POST:** el código es el identificador público de la entrada y en la Etapa III va a ser el
  contenido del QR. En la URL quedaría en la bitácora de solicitudes (`path`), en los logs de
  proxies y en el historial. El cuerpo no lo registra ningún componente.
- **Desvío deliberado de REST:** es una lectura sin efectos por `POST`. El OpenAPI lo documenta así
  ("consulta sin efectos") y el endpoint no exige `Idempotency-Key`, porque repetirlo no cambia nada.
- **Alternativas descartadas:**
  - `GET /api/v1/tickets/{codigo_ticket}`: deja el código en el path de la bitácora.
  - `GET` con el código en un header: es menos habitual para un cliente y exige asegurar que ningún
    componente loguee headers.
- **Roles:** el dueño (cualquier usuario autenticado, porque solo ve lo propio) o `admin`. Igual que
  en órdenes, no se exige `customer`. La lista `GET /api/v1/tickets` sigue exigiendo `customer`.

### D4. Bitácora de solicitudes
Con el código en el cuerpo, la bitácora registra `POST /api/v1/tickets/consulta` (en `path` y en
`route`), el status y el `user_id`, sin el código. Un test de integración lo comprueba leyendo la
salida del logger, para la consulta exitosa y para el 404. La página tampoco registra el código: ante
un error se loguea solo el tipo.

El problema general (otras rutas con ids en el path) lo resuelve el change aparte de `platform`
`etapa1-platform-log-ruta`, que hace que el middleware guarde la plantilla en `path`. Este change no
depende de ese.

### D5. Interfaz Reflex: página sin el código en la URL
- `EntradaState` tiene el campo `codigo: str = ""` (estado de la sesión del navegador en el backend de
  Reflex, nunca en la URL) y el evento `abrir(codigo: str)`, que guarda el código y hace
  `rx.redirect("/entradas")`.
- En `/mis-entradas` y `/compra/[orden_id]`, cada ticket es un botón o link con
  `on_click=EntradaState.abrir(codigo)`.
- `/entradas` (`EntradaState.on_load` → `resolve_page_session` → `ConsultarTickets.por_codigo`):
  - sin sesión, al login con `next` = `/entradas`;
  - sin código en el estado (por ejemplo, si se abre la URL directamente en otra pestaña),
    `rx.redirect("/mis-entradas")`;
  - con el código, los estados `ok`, `no_encontrada` y `no_disponible`.
  - Después del login el estado se pierde y vuelve a "Mis entradas". Está aceptado: es el mismo
    flujo que elegir la entrada de nuevo.
- Muestra el nombre del evento, el inicio y el fin (`_fecha` y `_hora` de `evento.py`), el sector, el
  lugar ("Fila A, asiento 1" o "General"), un badge de estado ("Válida", "Cancelada" o "Devuelta",
  con texto y no solo color), el precio con `formatear_ars` y el código en `rx.code`. Tiene los links
  "Ver la compra" (`/compra/{orden_id}`) y "Mis entradas".
- Se registra con `app.add_page(..., route="/entradas", title="Entrada | tiketeAR")` en `sales.py`.
- Mockup nuevo `docs/mockups/sales/entrada.svg`, con el formato de `compra.svg`: el detalle de una
  entrada numerada y la variante "Entrada no encontrada".
- **Alternativa descartada:** `/entradas/{codigo}`. Se puede compartir y recargar, pero el código
  queda en el historial del navegador y en la bitácora de la interfaz.

### D6. Caché
Ninguna. Es un dato privado por usuario: se lee siempre de PostgreSQL y la respuesta lleva
`Cache-Control: no-store`, igual que el resto de las compras.

### D7. Concurrencia e idempotencia
Es una lectura sin efectos, aunque use `POST`: no hay locks ni `Idempotency-Key`, y repetirla
devuelve lo mismo. Se lee en una transacción de solo
lectura (`LecturaDeComprasSql`). Los tickets se emiten una sola vez y son inmutables en la Etapa I,
así que no hay escrituras concurrentes que considerar.

### D8. Interacciones con otros servicios

| Interacción | Tipo | Si falla |
|---|---|---|
| sales → identity (JWKS, para validar el JWT) | Sync HTTP, caché de `ticketera-auth` | Claves en caché; sin claves → 503 en la API y aviso en la página (sin cambios) |

No hay contratos nuevos entre microservicios. El endpoint es parte de la API publicada de sales.

### Diagrama de secuencia: detalle de un ticket

```mermaid
sequenceDiagram
    participant U as cliente (página o API)
    participant S as sales
    participant DB as PostgreSQL (sales)
    U->>S: POST /api/v1/tickets/consulta {codigo_ticket} (JWT)
    alt cuerpo sin código o código no UUID
        S-->>U: 422
    else
        S->>DB: SELECT ticket + ítem + sector + asiento + evento WHERE codigo_ticket = :c (solo lectura)
        alt no existe, o es de otro usuario y no es admin
            S-->>U: 404 TICKET_NOT_FOUND
        else
            S-->>U: 200 TicketDetalleOut (no-store)
        end
    end
```

### D9. Docker compose, configuración y README
- No hay contenedores, puertos, variables ni datos demo nuevos: se usan la compra demo y el usuario
  `cliente@ticketera.local` del README.
- README "Cómo levantar y verificar": después de la compra demo, elegir una entrada en
  `/mis-entradas`, ver su detalle en `/entradas`, y el `curl` de `POST /api/v1/tickets/consulta` con
  el token del cliente (200) y sin token (401).
  `services/sales/README.md` suma el endpoint.

## Risks / Trade-offs

- [Una lectura por `POST` se aparta de REST] → se documenta como consulta sin efectos. Es el precio
  de que el código no quede en URLs ni en logs.
- [`/entradas` no se puede compartir ni recargar en otra pestaña] → vuelve a "Mis entradas", donde
  se elige de nuevo. El detalle es personal y no hace falta compartirlo.
- [El código sigue visible en la página y en "Mis entradas"] → solo para el dueño con sesión. El
  riesgo de que funcione como portador aparece con el QR de la Etapa III, que va a necesitar
  validación en línea y un estado de uso.
- [Un `admin` puede ver cualquier entrada] → es el mismo criterio que órdenes y reservas. La
  bitácora registra quién consulta (`user_id`).
- [Sumar campos a `TicketVista`] → tienen valores por defecto y el único que la construye es el
  repositorio. Los tests existentes de tickets siguen valiendo.

## Migration Plan

1. Merge en `service/sales`: no hay migración ni datos que mover. La imagen nueva expone el endpoint
   y la página.
2. Rollback: revertir el merge (ver proposal).
