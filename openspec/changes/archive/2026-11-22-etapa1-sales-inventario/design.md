# Design

## Context

- sales hoy solo tiene su base (`sales/service-base`): app Reflex con FastAPI montada por
  `api_transformer`, `Container` perezoso (engine, Redis, JWKS), `log_entry` como única tabla y
  una migración inicial. Las capas `domain/` y `application/` están vacías.
- `ticketera-auth` ya trae lo necesario para los dos sentidos de la llamada:
  `require_service(*roles)` para exigir un token de servicio en el endpoint, y
  `ServiceTokenProvider` / `ServiceAuth` (httpx) para pedir un token `client_credentials` a
  identity (`SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET`, `AUTH_TOKEN_URL`).
- payments ya resolvió resiliencia HTTP con `tenacity` + `pybreaker` con `CircuitRedisStorage`
  y fail-open a memoria; se reutiliza el mismo patrón.
- catalog todavía no expone `sales-configuration` ni envía la notificación. Su contrato es un
  **supuesto** (ver "Contrato esperado de catalog").
- Fuente del modelo: `docs/sales/modelo-de-datos.md`, secciones 1, 2.1–2.3, 4, 8, 10 y 11.

## Goals / Non-Goals

**Goals:**
- Inventario local correcto por construcción: las invariantes las garantiza la base, no solo el
  código.
- Sincronización todo o nada, idempotente y serializada por evento.
- Disponibilidad siempre leída de la fuente de verdad, con una vista consistente.
- El modelo y los locks quedan listos para que el change de reservas los reutilice sin migrar
  datos.

**Non-Goals:**
- Reservas, órdenes, tickets, `intento_reserva`, `outbox` y la tabla de eventos procesados.
- Reconciliación periódica con catalog ante notificaciones perdidas (no definida; catalog
  reintenta).
- El lado de catalog del contrato (otro change, del servicio catalog).
- Caché de disponibilidad.

## Microservicios, bounded contexts y agregados

| Servicio | Rol en este change |
|---|---|
| **sales** (Ventas) | Dueño del inventario. Único servicio que se modifica. |
| **catalog** (Catálogo) | Dueño de eventos, sectores, asientos y precios. Notifica y responde la configuración (supuesto). |
| **identity** | Emite los tokens de servicio de `catalog` y `sales`. Solo cambia su configuración en el compose. |

**Agregado `InventarioDeEvento`** (raíz: `EstadoVentaEvento`), con las entidades
`SectorInventario` y `AsientoInventario`. Value objects: `ConfiguracionDeVenta` (la foto que
devuelve catalog, ya validada), `VentanaDeVentas` (`[desde, hasta)`), `Precio` (Decimal de 2
decimales, ARS), `EstadoVenta`, `TipoSector`, `EstadoAsiento`.

Servicio de dominio `ConciliadorDeInventario`: dado el inventario local (o ninguno) y una
`ConfiguracionDeVenta`, devuelve el plan (`creado`, `actualizado`, `sin_cambios`) o lanza
`ConfiguracionInmutable`. Puertos: `CatalogoDeEventos`, `RepositorioInventario`, `Reloj`.

**Eventos de dominio:** ninguno se registra en este change (no hay `outbox`). La sincronización
reemplazará en la Etapa III la notificación HTTP por el consumo de `EventoPublicado` /
`EventoActualizado` de catalog.

## Decisions

### D1. Comunicación HTTP con catalog (desvío deliberado del `config.yaml`)
El patrón general pide eventos por Redis Streams con outbox para lo que no necesita respuesta
inmediata. En la Etapa I la sincronización es un **push HTTP** de catalog seguido de un **pull
HTTP** de sales, como fija `docs/sales/modelo-de-datos.md` §1 y §8.
- **Por qué:** la comunicación por eventos está planificada para la Etapa III; el push con
  "volvé a consultar" no necesita versionado de snapshots y su lógica ("consultar el estado
  vigente y aplicarlo") se conserva igual cuando el disparador pase a ser un evento.
- **Alternativa descartada:** consumir un stream de catalog ya en la Etapa I (requiere outbox y
  relay en catalog, que no están en su alcance).
- **Migración (Etapa III):** catalog publica `EventoPublicado` / `EventoActualizado`; sales los
  consume deduplicando por `event_id` y llama al mismo caso de uso `SincronizarInventario`.

### D2. Punto abierto 1 — tipos de los ids de catalog → **Decisión: BIGINT**
`evento_id`, `sector_evento_id` y `asiento_evento_id` son `BIGINT` y los path params son `int`
(un id no numérico responde 422). Si catalog adoptara UUID, se cambia en una migración antes de
tener datos reales; el supuesto del contrato de catalog lo fija como entero.

### D3. Punto abierto 3 — cliente y rol de servicio → **Decisión: cliente `catalog`, rol `sales:inventario`**
- La notificación exige `require_service("sales:inventario")`: un token de usuario (aun `admin`)
  o de otro servicio sin ese rol recibe 403.
- Para consultar a catalog, el cliente `sales` suma el rol `catalog:reader` (supuesto: es el rol
  que exigirá catalog en `sales-configuration`).
- En `docker-compose.yml` (servicio `identity`): `SERVICE_CLIENTS` pasa a
  `sales,payments-simulador,catalog`; `SERVICE_CLIENT_CATALOG_SECRET` (default
  `dev-catalog-secret-change-me`), `SERVICE_CLIENT_CATALOG_ROLES=sales:inventario` y
  `SERVICE_CLIENT_SALES_ROLES=payments:client,catalog:reader`. Las variables del contenedor
  `catalog` para usar ese cliente las agrega el change de catalog.

### D4. Punto abierto 4 — respuesta de la notificación → **Decisión: 200 síncrono**
La sincronización termina dentro del request y responde 200 con el resultado.
- **Por qué:** catalog sabe en el momento si tiene que reintentar (503) o si hay un error de
  contrato (409/502); con 202 haría falta un estado de sincronización consultable y una cola,
  que no se justifican para un evento con cientos o pocos miles de asientos.
- **Alternativa descartada:** 202 con la sincronización en segundo plano.
- **Límite:** si un evento tuviera decenas de miles de asientos, la duración podría acercarse al
  timeout de catalog. Se revisa en la Etapa III junto con el paso a eventos.

### D5. Punto abierto 5 — acceso a la disponibilidad → **Decisión: público**
`GET /api/v1/events/{event_id}/availability` y la página `/eventos/{evento_id}` no exigen sesión,
igual que el catálogo de eventos: cualquier visitante puede ver qué hay disponible antes de
iniciar sesión. Reservar sí exigirá `customer` (change de reservas). No expone datos personales
(no incluye `reserva_id` ni `retencion_vence_en`).

### D6. Serialización por evento con advisory lock transaccional
`SincronizarInventario` abre la transacción, toma
`pg_advisory_xact_lock(hashtextextended('sales:inventario:' || :evento_id, 0))` y **con el lock
tomado** consulta a catalog y escribe. El lock se libera solo con `COMMIT` o `ROLLBACK`.
- **Por qué:** sin número de versión, la única forma de que una consulta vieja no pise una nueva
  es que la segunda notificación consulte a catalog después de que la primera escribió.
- **Clave con prefijo** en lugar de `pg_advisory_xact_lock(evento_id)` pelado: evita colisiones
  con los advisory locks que usarán las reservas (clave por usuario + K1).
- `SET LOCAL lock_timeout = '15s'`: si el lock no se obtiene, se responde 503 con `Retry-After`.
- Mientras se consulta a catalog la transacción está abierta y ocupa una conexión; el timeout
  HTTP acota esa duración (ver D8).
- El evento se inserta con `INSERT ... ON CONFLICT DO NOTHING` sobre su PK. Los sectores y asientos
  se insertan sin `ON CONFLICT`: con el lock tomado, un choque con sus unique solo puede venir de
  ids de catalog que ya pertenecen a **otro** evento, y se responde 502
  `CATALOG_INVALID_CONFIGURATION` con `ROLLBACK` completo (ignorarlo dejaría el evento a medias).
  La unicidad la garantiza la base en los dos casos.

### D7. Aplicación todo o nada e inmutabilidad
1. Se obtiene la configuración completa (todas las páginas de asientos) **antes** de escribir.
2. Se valida el contrato (`ConfiguracionDeVenta`): fechas coherentes (`inicia_en < finaliza_en`,
   `ventas_desde < ventas_hasta <= inicia_en`), capacidad y precio ≥ 0, tipo conocido, ids no
   repetidos, numerado con capacidad = cantidad de asientos. Si falla → 502
   `CATALOG_INVALID_CONFIGURATION`.
3. El conciliador compara con lo local:
   - evento nuevo → inserta evento, sectores y asientos, con el estado derivado de catalog
     (`publicado` → `HABILITADO`). Como todo va en la misma transacción, "habilitado solo con el
     inventario completo" se cumple por atomicidad;
   - evento existente con sectores/asientos idénticos → actualiza estado, nombre, owner y fechas
     si cambiaron (`actualizado`) o nada (`sin_cambios`);
   - cualquier diferencia de sectores o asientos → `ConfiguracionInmutable` → 409, `ROLLBACK`.
- `actualizado_en` lo setea el backend en cada escritura.

### D8. Cliente de catalog: timeout, reintentos y circuit breaker
- `httpx.Client` con `ServiceAuth` de `ticketera-auth` (cliente `sales`), `timeout` de 5 s
  (`CATALOG_TIMEOUT_SECONDS`), header `X-Request-ID` propagado.
- `tenacity`: hasta 3 intentos con backoff exponencial (0,2 s → 2 s) ante timeout, error de
  conexión o 5xx. Son lecturas, por eso son idempotentes. 404 → `EventoNoEncontrado`; otros 4xx →
  `CatalogoRechazo` (502 `CATALOG_REJECTED`), sin reintento.
- `pybreaker` con `CircuitRedisStorage` (`sales:breaker:catalog`), `fail_max=5`,
  `reset_timeout=30 s`; los 4xx no cuentan; una sincronización con reintentos agotados cuenta como
  una falla. Si Redis no responde al crearlo, breaker en memoria (fail-open), como payments.
- Token de servicio no disponible (`ServiceTokenUnavailable`) → 503 `CATALOG_UNAVAILABLE`.
- **Comportamiento degradado:** sin catalog no hay sincronización; el inventario local queda
  como estaba y la disponibilidad se sigue sirviendo desde la base de sales.

### D9. Disponibilidad: lectura consistente y sin caché
- Una transacción `REPEATABLE READ` de solo lectura con una consulta del evento, una de sectores
  y una de asientos de los sectores numerados (ordenados por `fila`, `numero`), usando
  `ix_sales_inventario_sector_evento` e `ix_sales_inventario_asiento_sector`.
- `disponibles = capacidad - cantidad_reservada - cantidad_vendida`;
  `a_la_venta = estado == HABILITADO and ventas_desde <= ahora < ventas_hasta`.
- **Caché:** ninguna en este change. Respuesta con `Cache-Control: no-store`. La disponibilidad
  es el dato que decidirá una venta, y el `config.yaml` solo permite cachearla para mostrar con un
  TTL muy corto; se deja para la Etapa II si las pruebas de carga lo piden.

### D10. Página `/eventos/[evento_id]`
- `EventoDisponibilidadState.on_load` lee `evento_id` de la ruta y llama directamente al caso de
  uso `ConsultarDisponibilidad` (mismo proceso, sin HTTP).
- Pública: no usa `resolve_page_session`. Encabezado con el logo y estilos compartidos.
- Plano por fila con un símbolo y un texto accesible por estado además del color
  (`DISPONIBLE` ○, `RESERVADO` ◐, `VENDIDO` ●) y leyenda. Sectores generales: precio y
  "N disponibles de M". Aviso según estado ("Ventas no iniciadas", "Ventas cerradas",
  "Evento suspendido", "Evento cancelado"). Sin controles de reserva.
- Mockup en `docs/mockups/sales/evento-disponibilidad.svg` y `docs/mockups/sales/README.md`,
  con el mismo formato que los de payments.

### D11. Datos demo
- En el `lifespan` de la API, si `SALES_DEMO_SEED` (default `true`), `SembrarEventoDemo` toma el
  mismo advisory lock del evento demo y, si no existe, inserta (no actualiza):
  - `evento_id = 900001` (fuera del rango que catalog asignará en local), "Recital demo tiketeAR",
    `owner_id = SALES_DEMO_OWNER_ID` (UUID fijo por defecto), `HABILITADO`;
  - fechas calculadas al primer arranque: `ventas_desde = ahora - 1 día`,
    `inicia_en = ventas_hasta = ahora + 30 días`, `finaliza_en = inicia_en + 3 h`;
  - "Platea" `NUMERADO`, filas A–E × asientos 1–10 (50), precio 15000.00, ids de sector `900101`
    y de asientos `9001001..9001050`;
  - "Campo" `GENERAL`, capacidad 200, precio 8000.00, id `900102`.
- El seed pasa por el dominio (`ConfiguracionDeVenta` + conciliador), así cumple las mismas
  validaciones. Cuando catalog sincronice eventos reales, se desactiva con `SALES_DEMO_SEED=false`.

### D12. Modelo de datos y migración
Tablas según `docs/sales/modelo-de-datos.md` §2.1–2.3, en el schema `sales`, como `rx.Model`
(SQLModel), con estos `CHECK`, unique e índices (§4):

| Tabla | Restricciones |
|---|---|
| `estado_venta_evento` | PK `evento_id`; `ck_..._estado IN (PENDIENTE, HABILITADO, SUSPENDIDO, CANCELADO)`; `inicia_en < finaliza_en`; `ventas_desde < ventas_hasta`; `ventas_hasta <= inicia_en` |
| `inventario_sector` | FK `evento_id`; `UNIQUE(sector_evento_id)`; `tipo_sector IN (NUMERADO, GENERAL)`; `capacidad`, `cantidad_reservada`, `cantidad_vendida`, `precio >= 0`; `cantidad_reservada + cantidad_vendida <= capacidad`; índice `ix_sales_inventario_sector_evento` |
| `inventario_asiento` | FK `inventario_sector_id`; `UNIQUE(asiento_evento_id)`; `estado IN (DISPONIBLE, RESERVADO, VENDIDO)`; `(estado = 'RESERVADO') = (reserva_id IS NOT NULL AND retencion_vence_en IS NOT NULL)` y ambos NULL fuera de `RESERVADO`; índices `ix_sales_inventario_asiento_sector` e `ix_sales_inventario_asiento_reserva` (parcial) |

- `inventario_asiento.reserva_id` es `BIGINT NULL` **sin FK** en este change, porque `reserva` no
  existe todavía; el change de reservas agrega la FK.
- Una sola revisión Alembic generada con `reflex db makemigrations` y ajustada a mano para los
  `CHECK` y los índices parciales, con `downgrade` que borra las tres tablas.

### D13. API (contratos de sales)

**`PUT /api/v1/events/{event_id}/inventory`** — tag `inventario`, rol de servicio
`sales:inventario`. Sin cuerpo.

| Código | Cuerpo | Cuándo |
|---|---|---|
| 200 | `SincronizacionOut {evento_id: int, estado: str, sectores: int, asientos: int, resultado: "creado"\|"actualizado"\|"sin_cambios"}` | Sincronización aplicada |
| 401 / 403 | `AuthErrorDetail` | Sin token / no es servicio o sin rol |
| 404 | `ErrorOut {code: "EVENT_NOT_FOUND", detail}` | catalog no conoce el evento |
| 409 | `ErrorOut {code: "IMMUTABLE_CONFIGURATION"}` | Cambio de sectores/asientos |
| 422 | validación de FastAPI | `event_id` no entero |
| 502 | `ErrorOut {code: "CATALOG_INVALID_CONFIGURATION" \| "CATALOG_REJECTED"}` | Error de contrato |
| 503 | `ErrorOut {code: "CATALOG_UNAVAILABLE"}` + `Retry-After: 10` | catalog, identity o el lock no disponibles |

**`GET /api/v1/events/{event_id}/availability`** — tag `disponibilidad`, público.

| Código | Cuerpo |
|---|---|
| 200 | `DisponibilidadOut {evento_id, nombre, estado, inicia_en, finaliza_en, ventas_desde, ventas_hasta, a_la_venta: bool, sectores: [SectorOut {sector_evento_id, nombre, tipo_sector, precio: "15000.00", capacidad, disponibles, asientos: [AsientoOut {asiento_evento_id, fila, numero, estado}] \| null}]}` + `Cache-Control: no-store` |
| 404 | `ErrorOut {code: "EVENT_NOT_FOUND"}` |
| 422 | `event_id` no entero |

### D14. Contrato esperado de catalog (supuesto explícito)
Lo implementa el change de catalog; si difiere, se ajusta solo el adaptador
`infrastructure/catalog_client.py`.

`GET {CATALOG_API_URL}/api/v1/events/{event_id}/sales-configuration` — token de servicio con
`catalog:reader`.
```json
{
  "evento_id": 101,
  "nombre": "Recital X",
  "owner_id": "3f0c…-uuid",
  "estado": "publicado",
  "inicia_en": "2026-12-20T21:00:00-03:00",
  "finaliza_en": "2026-12-21T00:00:00-03:00",
  "ventas_desde": "2026-11-25T10:00:00-03:00",
  "ventas_hasta": "2026-12-20T21:00:00-03:00",
  "sectores": [
    {"sector_evento_id": 11, "nombre": "Platea", "tipo": "NUMERADO", "capacidad": 50, "precio": "15000.00"},
    {"sector_evento_id": 12, "nombre": "Campo", "tipo": "GENERAL", "capacidad": 200, "precio": "8000.00"}
  ]
}
```
`estado` ∈ {`borrador`, `publicado`, `suspendido`, `cancelado`}; 404 si el evento no existe.

`GET {CATALOG_API_URL}/api/v1/events/{event_id}/sectors/{sector_evento_id}/seats?page=N&page_size=500`
→ `{"items": [{"asiento_evento_id": 1001, "fila": "A", "numero": 1}], "page": 1, "page_size": 500, "total": 50}`.

Catalog → sales: `PUT {SALES_API_URL}/api/v1/events/{event_id}/inventory` con su token de
servicio (cliente `catalog`), reintentando con backoff ante 503 o error de red.

### D15. Interacciones con otros servicios

| Interacción | Tipo | Si falla |
|---|---|---|
| catalog → sales (notificación) | Sync HTTP | catalog reintenta; la notificación es idempotente |
| sales → catalog (`sales-configuration`, asientos) | Sync HTTP, dentro de la notificación | 503 `CATALOG_UNAVAILABLE`, sin cambios locales |
| sales → identity (token de servicio) | Sync HTTP, cacheado por `ServiceTokenProvider` | 503 `CATALOG_UNAVAILABLE` |
| sales → identity (JWKS, validar el token de catalog) | Sync HTTP, caché de `ticketera-auth` | Claves anteriores; sin claves → 503 |

### D16. Concurrencia e idempotencia

| Operación | Mecanismo |
|---|---|
| Notificaciones del mismo evento (repetidas o simultáneas) | Advisory lock transaccional por evento (pesimista) + unique de la base (`ON CONFLICT DO NOTHING` en el evento). Idempotente por estado: no necesita `Idempotency-Key` porque no tiene cuerpo y su efecto es "aplicar lo vigente". |
| Seed en réplicas simultáneas | Mismo advisory lock + inserción solo si no existe |
| Disponibilidad durante una sincronización | `REPEATABLE READ` + sincronización atómica |
| Contadores de sector | `CHECK` en la base (sin escrituras concurrentes de contadores en este change; las reservas usarán `FOR UPDATE` / `UPDATE` condicional) |

### Diagrama de secuencia: sincronización

```mermaid
sequenceDiagram
    participant C as catalog
    participant S as sales API
    participant DB as PostgreSQL (sales)
    participant I as identity
    C->>S: PUT /api/v1/events/101/inventory (token servicio catalog)
    S->>S: require_service("sales:inventario")
    S->>DB: BEGIN; pg_advisory_xact_lock(hash('sales:inventario:101'))
    S->>I: POST /api/v1/oauth/token (si no hay token vigente)
    I-->>S: access_token (sales, catalog:reader)
    S->>C: GET /api/v1/events/101/sales-configuration
    C-->>S: 200 configuración
    loop por sector numerado y página
        S->>C: GET /api/v1/events/101/sectors/{id}/seats?page=N
        C-->>S: 200 asientos
    end
    S->>S: validar ConfiguracionDeVenta + conciliar con lo local
    alt válido y compatible
        S->>DB: INSERT/UPDATE evento, sectores, asientos; COMMIT
        S-->>C: 200 {resultado}
    else inmutable / inválido
        S->>DB: ROLLBACK
        S-->>C: 409 / 502
    else catalog o identity no responden (tras reintentos o circuito abierto)
        S->>DB: ROLLBACK
        S-->>C: 503 + Retry-After
    end
```

### D17. Docker compose, configuración y README
- Sin contenedores nuevos ni puertos nuevos (sales sigue en `3003`/`8003`; catalog en `8002`).
- Servicio `sales`: `CATALOG_API_URL` (default `http://catalog:8002`), `CATALOG_TIMEOUT_SECONDS`
  (5), `SERVICE_CLIENT_ID=sales`, `SERVICE_CLIENT_SECRET=${SERVICE_CLIENT_SALES_SECRET:-dev-sales-secret-change-me}`,
  `AUTH_TOKEN_URL` (default de `ticketera-auth`), `SALES_DEMO_SEED` (`true`),
  `SALES_DEMO_OWNER_ID`. Todas con default funcional; `settings.py` falla nombrando la variable
  si alguna es inválida.
- Servicio `identity`: variables de D3. `.env.example` las documenta.
- El healthcheck no cambia: sales no depende de catalog para estar `ready`.
- README "Cómo levantar y verificar": URL `http://localhost:3003/eventos/900001`, la consulta
  `curl http://localhost:8003/api/v1/events/900001/availability`, el cliente `catalog` en la
  tabla de clientes de servicio y el rol nuevo de `sales`.

## Risks / Trade-offs

- [Transacción abierta durante la llamada a catalog] → timeout HTTP de 5 s con 3 intentos,
  `lock_timeout` de 15 s y pool de conexiones acotado; la sincronización es poco frecuente.
- [Notificación perdida si sales está caído y catalog agota sus reintentos] → fuera de alcance
  (no hay reconciliación); se documenta y se resuelve con eventos en la Etapa III.
- [El contrato de catalog es un supuesto] → aislado en un adaptador con tests de contrato con
  respuestas grabadas; si catalog lo cambia, solo se toca ese archivo y sus tests.
- [`owner_id` del evento demo no coincide con el usuario demo de identity, que tiene UUID
  aleatorio] → configurable con `SALES_DEMO_OWNER_ID`; no afecta este change, solo a la
  liquidación al owner cuando haya compras.
- [Sin caché, la página de un evento muy demandado pega siempre en la base] → consultas por
  índice y respuesta chica; se reevalúa con las pruebas de carga de la Etapa III.
- [409 por inmutabilidad bloquea reprogramaciones si catalog además cambió un precio] → la
  respuesta lo informa a catalog con el código; corregir la configuración en catalog y renotificar.

## Migration Plan

1. Merge en `service/sales`: la imagen nueva aplica la migración al arrancar (`reflex db migrate`)
   y el `lifespan` siembra el evento demo.
2. Identity toma el cliente `catalog` y el rol nuevo de `sales` al arrancar con las variables
   del compose.
3. Rollback: revertir el merge y `alembic downgrade -1` (borra las tres tablas); identity
   desactiva el cliente `catalog` al arrancar sin él.

## Open Questions

- Tamaño de página que usará catalog para los asientos (se asume 500; el cliente sigue `total`
  y no depende del valor).
