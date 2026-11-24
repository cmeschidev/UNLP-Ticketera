# Design

## Context

`catalog` ya tiene contenedor en `:3002`/`:8002`, schema propio, healthchecks, Swagger,
`GET /api/v1/sesion`, `GET /api/v1/events` y las páginas `/` y `/events`. El middleware
`RequestLogMiddleware` + `JwtAuthenticator` valida el access token de identity antes del handler.
El agregado `Evento` ya existe con `id`, `nombre`, `descripcion`, `fecha_inicio`, `hora_inicio`,
`lugar`, `direccion`, `inicio_venta`, `owner_id`, `publicado` y `Sector`es locales. El repositorio
solo implementa `listar_publicados`. Falta todo el camino de escritura y la noción de propiedad.

Comportamiento de autenticación verificado en `ticketera_auth` (no asumido):

| Request | Resultado |
| --- | --- |
| Sin token | 401 con `WWW-Authenticate: Bearer`; el handler no se ejecuta |
| Token de usuario con el rol requerido | Handler ejecutado con `Principal.user_id` del `sub` |
| Token de usuario sin el rol | 403 |
| Token de servicio | 403 con `require_roles` por defecto |
| Token inválido/vencido | 401 |
| Token con cookie en POST/PUT y `Origin` no permitido | 403 de `_check_origin` |
| identity caído sin claves en caché y con token | 503 del middleware |

## Goals / Non-Goals

**Goals:**
- Que un `event_owner` pueda crear, editar, consultar y publicar sus eventos desde la API y desde
  la interfaz de `catalog`.
- Que un `admin` global pueda consultar, editar y publicar cualquier evento sin cambiar su owner.
- Que el listado público siga mostrando solo eventos publicados, sin cambiar su contrato.
- Que la propiedad se compruebe en el caso de uso, con el `owner_id` del token como única fuente.
- Que la publicación sea válida, con fechas y horas completas, y atómica ante dos intentos
  simultáneos.

**Non-Goals:**
- Sectores nuevos, asientos, disponibilidad, reservas, venta ni `sales-configuration`.
- Stream `catalog.evento`, outbox, relay, `payments.pago.*` ni notificaciones.
- Columna `estado`, `zona_horaria`, `fin_evento` ni `version_evento`; reprogramación ni
  cancelación. La zona de referencia es una constante del dominio; si aparece un requisito real de
  eventos en varias zonas se propondrá columna con justificación en otro change.
- Cambios de IDs, de longitudes, de roles, de Identity, de Sales, de Payments ni de compose.
- Panel global de administración, ruta `/admin/...` ni listado de todos los eventos para `admin`.
  El admin consulta por `evento_id` con las mismas rutas `/api/v1/owner/events/{evento_id}`.
- Imágenes, búsqueda, caché, ETag, `Cache-Control` ni claves de Redis.

## Convención de nomenclatura (cerrada)

| Elemento | Regla | Aplicación en este change |
| --- | --- | --- |
| Rutas de API | Técnicas, inglesas, bajo `/api/v1/...` | `/api/v1/owner/events` y `/api/v1/owner/events/{evento_id}/publish` |
| Tag OpenAPI | Inglés | `owner-events` (nuevo; `events` queda para el listado público) |
| Rutas de Reflex | Inglesas | `/owner/events`, `/owner/events/nuevo`, `/owner/events/{evento_id}` |
| Dominio, casos de uso y repositorios | Español | `Evento`, `CrearEvento`, `EditarEvento`, `PublicarEvento`, `RepositorioEventos` |
| DTOs | Español, patrón `...Out`/`Pagina...` | `EventoGestionIn`, `EventoGestionOut`, `PaginaEventosPropios` |
| Campos JSON | Iguales al contrato público, más `estado` y `owner_id` en gestión | `id`, `nombre`, `descripcion`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde`, `sectores`, `estado`, `owner_id`; envoltura `items`/`page`/`size`/`total` |
| Estados expuestos | Minúsculas | `borrador`, `publicado` |
| Parámetros de query | Como en el listado actual | `page`, `size` |
| Textos visibles | Español | "Mis eventos", "Nuevo evento", "Publicar", "Borrador", "Publicado" |
| Estados de Reflex | Español | `MisEventosState`, `FormularioEventoState` |

## Decisions

### 1. Un solo agregado, con `publicado` como estado persistido

Se conserva el booleano `publicado` existente; no se agrega columna `estado`. El DTO de gestión
calcula `estado = "publicado" if publicado else "borrador"`. Alternativa descartada: una columna
`estado` con más valores, que anticiparía reprogramación/cancelación y duplicatedaría fuentes de
verdad con el change `etapa1-catalog-contrato-eventos`, hoy solo de spec.

`Evento` gana cuatro comportamientos: `crear_borrador(...)`, `editar_basico(...)` (solo si
`publicado is False`), `publicar()` (solo si `publicado is False` y pasa `validar_publicacion()`) y
`validar_publicacion()`. Los sectores existentes del agregado no se tocan: los eventos nuevos se
crean con `sectores=[]`, algo ya admitido por `catalog/event-catalog` (`precio_desde: null`).

### 2. IDs y propiedad

`id` se genera con `uuid.uuid4()` como texto de 36 caracteres, dentro del tipo actual. `owner_id`
se llena con `Principal.user_id`, el `sub` del JWT de identity, en la columna `varchar(64)` ya
existente. No se crea FK a identity, no se consulta su base y no se declara equivalencia canónica
entre `owner_id` de catalog y `owner_id` de payments: la matriz de identificadores sigue pendiente.
Los `owner_id` demo `o-1`/`o-2`/`o-3` no se reasignan; el owner demo verá su listado vacío hasta
crear eventos (decisión aprobada).

### 3. Datos y migración

No hay columnas nuevas: solo `CREATE INDEX ix_evento_owner_publicado_fecha_inicio_id ON evento
(owner_id, publicado, fecha_inicio, id)`. Cada método del repositorio que puede ver un evento
recibe `owner_id: str | None`, elegido por el **caso de uso** después de autorizar: valor concreto
para el owner, `None` para un admin verificado por su rol. `None` habilita el filtro global y
**nunca puede venir del request**. La SQL es, en todos los casos, parametrizada:

- Lectura: `WHERE id = :id AND (:owner_id IS NULL OR owner_id = :owner_id)`.
- Escritura: `... WHERE id = :id AND publicado = false AND (:owner_id IS NULL OR owner_id = :owner_id)`.
- `listar_por_owner(owner_id, ...)` exige `owner_id` no nulo y solo lo llama "Mis eventos".

Las actualizaciones fijan explícitamente solo los campos editables y `publicado`; nunca `id`,
`owner_id` ni `estado`. Ningún filtro de propiedad queda solo en presentación.

### 4. Concurrencia e idempotencia

`editar` y `publicar` usan `UPDATE evento SET ... WHERE id = :id AND publicado = false AND
(:owner_id IS NULL OR owner_id = :owner_id)`, después de que el caso de uso comprobó la propiedad;
si no afecta filas, application traduce a `EventoYaPublicado` → 409. Así dos publicaciones
simultáneas producen exactamente una transición. Para ediciones simultáneas sobre un mismo borrador
se adopta **last-write-wins** y se documenta: no hay sectores, stock ni contadores contendidos en
este change, y agregar `version` anticiparía el `version_evento` del contrato de eventos. No se usa
`Idempotency-Key` (no hay compra, pago ni reembolso); repetir `PUT` con el mismo cuerpo devuelve
200 con el mismo recurso, y repetir `publish` después del éxito devuelve 409.

### 5. Contrato de la API

| Método | Ruta | Tag | Request | Respuesta | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/v1/owner/events` | `owner-events` | `EventoGestionIn` | 201 `EventoGestionOut` | 401, 403, 422, 503, 500 |
| `GET` | `/api/v1/owner/events` | `owner-events` | query `page` (1..∞, default 1), `size` (1..100, default 20) | 200 `PaginaEventosPropios` | 401, 403, 422, 503, 500 |
| `GET` | `/api/v1/owner/events/{evento_id}` | `owner-events` | path `evento_id` | 200 `EventoGestionOut` | 401, 403, 404, 503, 500 |
| `PUT` | `/api/v1/owner/events/{evento_id}` | `owner-events` | `EventoGestionIn` | 200 `EventoGestionOut` | 401, 403, 404, 409, 422, 503, 500 |
| `POST` | `/api/v1/owner/events/{evento_id}/publish` | `owner-events` | sin cuerpo | 200 `EventoGestionOut` | 401, 403, 404, 409, 503, 500 |

Roles: `require_roles("event_owner")` en `POST`/`GET` de colección;
`require_roles("admin", "event_owner")` en las tres rutas por `evento_id`. Un `admin` sin
`event_owner` pasa esas tres rutas, pero recibe 403 en "Mis eventos".

`EventoGestionIn`: `nombre`, `descripcion | None`, `lugar`, `direccion | None`, `fecha_inicio`,
`hora_inicio`, `inicio_venta`. Con `extra="forbid"`: un cuerpo con `owner_id`, `publicado`,
`estado`, `sectores` o `id` se rechaza con 422.

`EventoGestionOut`: los campos de `EventoOut` más `owner_id` y `estado`. `PaginaEventosPropios`:
`items`, `page`, `size`, `total`. Importes como cadena; `precio_desde` es `null` sin sectores.

```json
{
  "id": "9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77",
  "nombre": "Concierto de primavera",
  "descripcion": null,
  "fecha_inicio": "2026-12-15",
  "hora_inicio": "20:00:00",
  "lugar": "Teatro Argentino",
  "direccion": null,
  "inicio_venta": "2026-11-01T00:00:00Z",
  "owner_id": "3f9a...",
  "estado": "borrador",
  "precio_desde": null,
  "sectores": []
}
```

### 6. Autorización y propiedad

- Las rutas de colección usan `require_roles("event_owner")`. `admin` sin `event_owner` recibe 403
  en `POST /api/v1/owner/events` y en `GET /api/v1/owner/events`; no hay listado global ni panel
  de administración.
- Detalle, edición y publicación usan `require_roles("admin", "event_owner")`.
- El **caso de uso**, no el router, decide el alcance con el `Principal` del token:
  1. si `"admin" in principal.roles` → filtro `owner_id = None` (acceso global);
  2. si no, y `evento.owner_id == principal.user_id` → filtro `owner_id = principal.user_id`;
  3. en cualquier otro caso → `EventoNoEncontrado` → 404, sin revelar existencia.
- El valor `None` del filtro solo puede originarse en el rol `admin` leído del JWT; el cliente
  nunca lo envía. Los tokens de servicio siguen fuera porque `require_roles` los rechaza.
- `admin` no escribe `owner_id`: la actualización conserva el propietario original.
- `GET /api/v1/events` sigue anónimo y con `publicado = true`.

### 7. Validaciones

**Zona horaria de referencia:** `ZONA_REFERENCIA = ZoneInfo("America/Argentina/Buenos_Aires")`,
constante en `catalog/domain/`, documentada en `design.md` y en el README. No se agrega columna:
los eventos de Etapa I son locales a la institución y no hay datos demo ni requisito que exija
varias zonas; agregar `zona_horaria` queda para un change que demuestre la necesidad.

**Construcción del instante:** `inicio_local = datetime.combine(fecha_inicio, hora_inicio,
tzinfo=ZONA_REFERENCIA)`, `inicio_utc = inicio_local.astimezone(UTC)`. `inicio_venta` debe ser
`datetime` con zona (si es naive, 422 en alta/edición) y se compara directamente con `inicio_utc`.
Ante una hora local inexistente por cambio de horario se responde 409; ante una hora ambigua se
usa la primera ocurrencia (`fold=0`) y se documenta.

**Reglas de publicación (409 con `campo`):**
- `inicio_local > datetime.now(ZONA_REFERENCIA)` (estricto: igual al ahora se rechaza).
- `inicio_venta <= inicio_utc` (estricto en el otro lado: igual al inicio se acepta).
- `nombre` y `lugar` no vacíos.

**Reglas de alta/edición (422):** textos y longitudes actuales, tipos de fecha/hora/datetime,
`inicio_venta` con zona horaria.

**No se exige sectores** para publicar: hacerlo bloquearía todos los eventos nuevos mientras no
haya integración con Sales. Es una limitación comercial explícita.

### 8. Flujo de publicación

```mermaid
sequenceDiagram
    participant O as Owner / admin
    participant M as RequestLogMiddleware
    participant A as POST .../publish
    participant U as PublicarEvento
    participant R as RepositorioEventos
    participant DB as PostgreSQL (schema catalog)

    O->>M: POST /api/v1/owner/events/{id}/publish
    M->>M: request_id + JWT + roles + origin
    alt sin token / rol insuficiente / token de servicio
        M-->>O: 401 o 403
    else autorizado
        M->>A: Principal
        A->>U: evento_id, actor
        U->>R: obtener_por_id(evento_id, owner_id=filtrado_por_rol)
        R->>DB: SELECT ... WHERE id=:id AND (:owner_id IS NULL OR owner_id=:owner_id)
        alt inexistente / owner ajeno sin admin
            U-->>A: EventoNoEncontrado → 404
        else ya publicado
            U-->>A: EventoYaPublicado → 409
        else borrador
            U->>U: validar_publicacion(inicio_local, inicio_utc, ahora)
            alt inválido
                U-->>A: PublicacionInvalida → 409
            else válido
                U->>R: publicar(id, owner_id=filtrado_por_rol)
                R->>DB: UPDATE ... SET publicado=true WHERE id=:id AND publicado=false AND (:owner_id IS NULL OR owner_id=:owner_id)
                alt 0 filas (otro request ganó)
                    R-->>U: Conflicto → 409
                else 1 fila
                    R-->>U: Evento publicado
                    A-->>O: 200 EventoGestionOut (estado "publicado")
                end
            end
        end
    end
```

### 9. Flujo de creación y edición

```mermaid
sequenceDiagram
    participant O as Owner / admin
    participant A as API /owner/events
    participant U as CrearEvento / EditarEvento
    participant R as RepositorioEventos
    participant DB as PostgreSQL

    O->>A: POST o PUT con EventoGestionIn
    A->>A: require_roles + extra="forbid"
    A->>U: filtro_owner calculado desde Principal, datos
    U->>U: validar textos, tipos e inicio_venta con zona
    alt POST
        U->>R: agregar(Evento borrador, uuid4, owner_id del token)
    else PUT
        U->>R: obtener_por_id + comprobar propiedad/admin + borrador
        U->>R: actualizar(... WHERE publicado=false AND (:owner_id IS NULL OR owner_id=:owner_id))
    end
    R->>DB: INSERT / UPDATE parametrizados
    DB-->>A: fila guardada
    A-->>O: 201 o 200 con EventoGestionOut
```

### 10. Interfaz, caché y eventos

`/owner/events` y `/owner/events/nuevo` exigen `event_owner`; `/owner/events/{evento_id}` admite
`admin` sin ese rol para consultar, editar o publicar por id. No se agrega enlace ni ruta de
administración global. Las tres páginas usan `resolve_page_session` como `/`: sin sesión redirigen
a identity; con sesión sin el rol correspondiente muestran aviso "Sin permiso". Reutilizan logo,
favicon, clases `tk-*` y `rx.text`/`rx.heading` para escapar datos. Se agrega
`docs/mockups/catalog/owner-events.svg`. No se publica nada en Redis, no se agrega outbox, no se
llama a Sales ni a Payments, y `docker-compose.yml`, puertos, healthchecks y `.env.example` quedan
intactos.

### 11. Relación con otros changes

- `etapa1-catalog-contrato-eventos` sigue activo y **solo de spec**. Este change no lo implementa,
  no lo cierra y no publica `catalog.evento.*`; cuando se implemente exigirá `fin`, `version_evento`
  y estados adicionales en un cambio posterior. La zona de referencia permite calcular `inicio` en
  UTC cuando se implemente ese contrato, sin haber agregado columna nueva.
- `.scratch/catalog-landing/spec.md` prevé imágenes "con la creación de eventos"; este change no
  agrega campos de imagen. Si la landing se implementa antes, debe coordinar la migración.
- `sales/inventory-sync` espera notificación HTTP, IDs `int64` y `sales-configuration`; este change
  no los provee y no modifica esa spec.

## Risks / Trade-offs

- [Acceso global de admin] → decisión aprobada: admin consulta, edita y publica cualquier evento
  sin `event_owner`; el caso de uso calcula el filtro nulo y la UPDATE nunca escribe `owner_id`.
  Riesgo residual: un admin podría editar un ajeno; se cubre con tests de auditoría del dato.
- [Ediciones concurrentes last-write-wins] → sin `version`, un guardado puede pisar otro; se
  documenta y se cubre con tests. Agregar versión ahora anticiparía `version_evento`.
- [Eventos publicados sin sectores] → visibles y no vendibles; se documenta en README hasta que
  exista el contrato de inventario.
- [Comparación temporal] → se usa una zona de referencia global explícita; si aparecen eventos en
  otras zonas se agregará columna con justificación en otro change.
- [Borradores completos] → no se pueden guardar a medias; evita columnas nullable y una migración
  mayor, pero obliga a cargar todos los campos en un solo formulario.

## Migration Plan

Sobre el sistema levantado: la migración nueva crea solo el índice al reiniciar `catalog`, sin
tocar datos ni `log_entry`. No hay coordinación con otros servicios. Rollback:
`reflex db downgrade` a `5759f691b78e` elimina el índice; revertir el código retira endpoints,
casos de uso y páginas. Los eventos creados mientras tanto conservan su `publicado`.
