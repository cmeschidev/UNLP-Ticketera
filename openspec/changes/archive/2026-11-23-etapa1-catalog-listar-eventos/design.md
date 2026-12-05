# Design

## Context

`catalog` (`etapa1-catalog-base`) ya tiene el contenedor en `:3002`/`:8002`, el schema con la
migración inicial (`a63b5652060a_initial_revision.py`, solo `log_entry`), healthchecks, Swagger,
`GET /api/v1/sesion` y la página `/` protegida. Las capas DDD están creadas pero vacías. El
middleware compartido (`RequestLogMiddleware` + `JwtAuthenticator`) autentica antes del handler.

Comportamiento de `ticketera-auth` verificado en el código (no asumido):

| Request | Resultado |
| --- | --- |
| Sin token | `AuthResult.anonymous()` inmediato: no se consulta el JWKS |
| Token válido, con o sin identity | Endpoint ejecutado con el `Principal` |
| Token vencido/inválido o header no `Bearer` | 401, endpoint no ejecutado |
| Token presente, identity caído y sin claves en caché | 503 (`KEYS_UNAVAILABLE`), endpoint no ejecutado |
| Token presente, identity caído pero con clave en caché | Se usa la clave cacheada; 200 si el token es válido |

Esto resuelve la contradicción del borrador anterior: **sin token, identity caído y sin claves no
da 503**; da 200. El 503 por claves solo ocurre cuando hay token. Ver
`packages/ticketera-auth/src/ticketera_auth/{middleware,keys,pages}.py` y
`tests/unit/test_authenticator.py::test_anonimo_con_identity_caido`.

`health.py` ya responde 503 en `/health/ready` cuando base o Redis fallan, así que la arquitectura
admite 503 para indisponibilidad identificable sin dependencias nuevas. Ver `proposal.md` y el spec
para el resto del comportamiento observable.

## Goals / Non-Goals

**Goals:**
- Que el catálogo tenga un primer dominio coherente (`Evento` con sus `Sector`es) y se consulte
  igual desde la API y desde la interfaz.
- Que un clon limpio levantado con Docker muestre eventos demo sin pasos manuales.
- Que el listado sea público y seguro por defecto: parametrizado, filtrado, escapado y sin
  filtración de errores.
- Dejar la puerta abierta al detalle de evento, la publicación y la venta en changes posteriores.

**Non-Goals:**
- Crear, editar, publicar o desactivar eventos desde la interfaz o la API.
- Disponibilidad, reservas, venta de tickets ni emisión de eventos de dominio.
- Caché de cliente o Redis, filtros por tipo/organizador/participante, orden por relevancia.
- Cambiar el middleware global de autenticación ni `/api/v1/sesion`.

## Convención de nomenclatura (cerrada)

| Elemento | Regla | Aplicación en este change |
| --- | --- | --- |
| Rutas de API | Técnicas, en inglés, bajo `/api/v1/...` | `GET /api/v1/events` |
| Tag OpenAPI | Inglés, como `users`/`auth` | `events` |
| Ruta técnica de Reflex | Inglés, aunque el título visible sea español | `/events`, título "Eventos" |
| Dominio, casos de uso y repositorios | Español, lenguaje ubicuo del bounded context | `Evento`, `Sector`, `ListarEventos`, `RepositorioEventos` (como `Usuario`, `ListarUsuarios`, `RepositorioUsuarios`) |
| DTOs Python | Español, patrón `UsuarioOut`/`PaginaUsuarios` | `EventoOut`, `SectorOut`, `PaginaEventos` |
| Campos JSON | Coherentes con los contratos existentes; no se traducen por cambiar la URL | `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde`, `sectores`; envoltura `items`, `page`, `size`, `total` |
| Parámetros de query | Como en `identity/presentation/api/users.py` | `page`, `size` |
| Textos visibles | Español, sin afectar nombres técnicos | "Eventos", "Fecha", "Hora", "Lugar", "Precio", "Ingresar", "Registrarse", "Mi cuenta", "Cerrar sesión" |
| Estado de Reflex | Español, como `InicioState` | `EventosState` |

Evidencia de los contratos existentes: `UsuarioOut` expone `id`, `email`, `nombre`, `roles`,
`activo`, `creado_en`; `PaginaUsuarios` expone `items`, `page`, `size`, `total`. Por eso los campos
de dominio del evento van en español y solo la envoltura de paginación conserva sus claves
técnicas. Los summaries de OpenAPI y los mensajes de error visibles están en español; los códigos
HTTP y las rutas no se traducen. Puertos `300N`/`800N` con N = índice del microservicio (1 identity,
2 catalog): `3002`/`8002`. En `docs/bitacora.md`, `N = 2` es ese índice, **no** la etapa; en
`etapa<N>-...`, N sí es la etapa. Este change es Etapa 1.

## Decisions

### 1. Un agregado `Evento` con sectores como entidades locales

`Evento` (id, nombre, descripción, fecha_inicio, hora_inicio, lugar, dirección, inicio_venta,
owner_id, publicado) es el agregado. Cada `Sector` (id, nombre, es_numerado, capacidad,
precio) pertenece a un evento. `owner_id` se guarda como identificador de texto: identity es
otro bounded context y no se crea FK ni se consulta su base. Alternativa descartada: tabla plana
sin sectores, que obligaría a cambiar DTO y migración cuando llegue la venta.

Las validaciones de fecha del dominio son solo de tipo: `fecha_inicio` es `date`, `hora_inicio` es
`time` e `inicio_venta` es `datetime`. No se compara `inicio_venta` con `fecha_inicio`. Se permite
consultar eventos con fechas pasadas mientras sigan publicados. La regla para impedir la creación
de eventos con fecha anterior o igual a la fecha actual se tratará en changes posteriores y queda
fuera del alcance de este change.

### 2. Tablas nuevas en el schema `catalog`

- `evento`: `id varchar(36) PK`, `nombre varchar(200) NOT NULL`, `descripcion text`,
  `fecha_inicio date NOT NULL`, `hora_inicio time NOT NULL`, `lugar varchar(200) NOT NULL`,
  `direccion varchar(300)`, `inicio_venta timestamptz NOT NULL`, `publicado boolean NOT NULL`,
  `owner_id varchar(64) NOT NULL`. Índice en `(publicado, fecha_inicio, id)`.
- `sector`: `id varchar(36) PK`, `evento_id varchar(36) NOT NULL` con FK a `evento(id)` ON DELETE
  CASCADE, `nombre varchar(100) NOT NULL`, `es_numerado boolean NOT NULL`,
  `capacidad integer NOT NULL > 0`, `precio numeric(10,2) NOT NULL >= 0`.

Cada `Sector` se distingue por su `id`; su `nombre` es descriptivo y no único (por ejemplo,
"Platea Este" y "Platea Oeste"). No se modelan categorías de sector.

Se definen con `SQLModel(table=True)` en `infrastructure/models.py`, se generan con
`reflex db makemigrations` y no cruzan al schema de otro servicio.

### 3. Consulta de solo lectura y parametrizada

El puerto `RepositorioEventos.listar_publicados(page, size)` devuelve `(items, total)`:
`COUNT` + `SELECT ... WHERE publicado = :publicado ORDER BY fecha_inicio, id LIMIT :size OFFSET
:offset`, con SQLModel/SQLAlchemy (`col()`, `where()`, `limit()`, `offset()`), nunca concatenación
de texto. `page` y `size` llegan validados como `int` desde `Query(ge=1, le=100)`, así que un
valor con SQL no alcanza la base. El caso de uso `ListarEventos` aplica el filtro de publicados
y calcula `precio_desde`. No hay mutaciones, así que no se necesitan `SELECT ... FOR UPDATE`,
versión optimista ni `Idempotency-Key`; se cubren con tests de concurrencia y repetición.

### 4. Contrato de la API

| Método | Ruta | Tag | Request | Respuesta 200 | Errores |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/events` | `events` | query `page` (int >= 1, default 1), `size` (int 1..100, default 20) | `PaginaEventos` | 401/503 del middleware, 422 parámetros inválidos, 503 base no disponible, 500 fallo inesperado |

DTOs, con el mismo patrón de clases y campos que `identity`:

- `EventoOut`: `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion | None`,
  `inicio_venta`, `precio_desde` como cadena decimal o `null` si no hay sectores,
  `sectores: list[SectorOut]`.
- `SectorOut`: `id`, `nombre`, `es_numerado`, `capacidad`, `precio` como cadena decimal.
- `PaginaEventos`: `items`, `page`, `size`, `total`.
- `ErrorOut` ya existe y se reutiliza.

`precio_desde` es `None` en el dominio cuando el evento no tiene sectores y se serializa como
`null` en JSON. No se usa `0.00`: cero es un precio válido y no significa "sin sectores". Las vistas
intermedias (`EventoView`, `SectorView`, `PaginaEventosView`) no se agregan: los DTOs se construyen
directamente desde las entidades del dominio, que son la representación compartida por FastAPI y
Reflex.

Ejemplo de respuesta:

```json
{
  "items": [
    {
      "id": "e-1",
      "nombre": "Concierto de primavera",
      "fecha_inicio": "2026-12-15",
      "hora_inicio": "20:00:00",
      "lugar": "Teatro Argentino",
      "direccion": null,
      "inicio_venta": "2026-11-01T00:00:00Z",
      "precio_desde": "100.00",
      "sectores": [
        {"id": "s-1", "nombre": "Platea numerada", "es_numerado": true, "capacidad": 100, "precio": "100.00"}
      ]
    }
  ],
  "page": 1,
  "size": 20,
  "total": 1
}
```

Importes como cadena para no perder precisión con `float`. **Roles requeridos: ninguno.** El router
se monta en `create_app()` con summary en español, `response_model` y
`responses={422, 503, 500}`. El middleware global no cambia: anónimo pasa, token inválido da 401,
token sin claves da 503.

### 5. Errores 503 vs 500

`infrastructure` traduce fallos identificables de PostgreSQL (error de conexión/timeout del
driver) a `CatalogoNoDisponible`, un error de aplicación nuevo junto a los existentes en
`application/errors.py`. `create_app()` registra handlers, igual que `identity._error_handlers`:

- `CatalogoNoDisponible` → 503 con `ErrorOut(detail="Catálogo no disponible")`.
- `Exception` no controlada → 500 con `ErrorOut(detail="Error interno")`, sin exponer `str(exc)`.

Los mensajes son fijos: ni el DSN, ni SQL, ni credenciales, ni stack traces llegan al cliente.
Los handlers registran `event`, tipo de excepción y `request_id` con structlog, sin secretos. El
`X-Request-ID` ya lo devuelve `RequestLogMiddleware`, que también registra `status_code` y
`duration_ms`. 422 lo produce FastAPI por la validación de `Query`. Ambos casos (503 y 500) se
prueban por separado; el test de 500 usa una excepción con un DSN falso en su mensaje y verifica
que no aparece en el body.

### 6. Seguridad básica

- **SQL injection:** parámetros enlazados en el repositorio y `int` validado en la API; se prueban
  valores con `;`, comillas y comentarios SQL, verificando 422 y que la tabla sigue intacta.
- **Publicados:** el `WHERE publicado = true` va en la consulta del repositorio y se comprueba
  tanto en API como en página; `total` cuenta solo publicados.
- **XSS:** la página usa `rx.text`/`rx.heading`, nunca HTML crudo; se prueba con un `nombre` que
  contiene `<script>alert(1)</script>` y se verifica que se renderiza escapado.
- **Errores:** mensajes genéricos; la bitácora no incluye tokens, credenciales ni SQL, cumpliendo
  la regla de `openspec/config.yaml`.

### 7. Semilla demo idempotente en la migración

La migración nueva inserta tres eventos publicados con ids deterministas y sus sectores
(`Platea numerada` y `Campo no numerado`) con `INSERT ... ON CONFLICT (id) DO NOTHING`, con el
`down_revision` correcto dentro de la cadena `a63b5652060a` → `2f647bd02629` → `5759f691b78e`. El downgrade elimina todo lo que agregó. Se eligió
la migración antes que un script de `entrypoint.sh`: corre en el arranque existente y es
determinista. Trade-off: esos eventos también existen en un despliegue real; condicionarlos por
variable queda para otro change.

### 8. Página `/events` con encabezado para anónimos

`EventosState.on_load` llama a `container.caso(uc.ListarEventos)` directamente, sin HTTP interno.
**No se llama a `resolve_page_session`**: esa función redirige a identity cuando no hay sesión
(ver `pages.py`), lo que rompería el acceso público. En su lugar se usa el mismo `TokenValidator`
del contenedor con `parse_cookie_header`/`ACCESS_TOKEN_COOKIE` y `TokenSource.COOKIE`: si hay
`Principal`, el encabezado muestra "Mi cuenta"/"Cerrar sesión"; si no, muestra "Ingresar" y
"Registrarse" apuntando a `identity_ui_url + /login` y `/registro`. Ante identity caído o token
inválido se muestra el encabezado de visitante sin redirigir.

Se registra la ruta en `catalog.py` manteniendo `/` intacta. La ruta es `/events` (identificador
técnico) y todo el contenido visible está en español: título "Eventos", etiquetas "Fecha", "Hora",
"Lugar" y "Precio". Los nombres de campo del contrato (`nombre`, `fecha_inicio`, `precio_desde`)
no se traducen en el JSON, aunque las etiquetas sí. Se reutilizan logo, favicon y clases `tk-*`.

Riesgo conocido: un cookie con token vencido hace que el middleware global rechace con 401/503 las
peticiones de estado de Reflex; la página inicial puede no hidratarse. No se cambia el middleware
en este change y se documenta en README.

### 9. Flujo de consulta

```mermaid
sequenceDiagram
    participant C as Cliente (navegador / curl)
    participant M as RequestLogMiddleware
    participant A as GET /api/v1/events
    participant U as ListarEventos
    participant R as RepositorioEventos
    participant DB as PostgreSQL (schema catalog)

    C->>M: GET /api/v1/events?page=1&size=20
    M->>M: request_id + autenticación
    alt token inválido/vencido
        M-->>C: 401 (global, sin cambios)
    else token sin claves de identity
        M-->>C: 503 (global, sin cambios)
    else anónimo o token válido
        M->>A: request
        A->>U: page, size
        U->>R: listar_publicados(page, size)
        R->>DB: COUNT + SELECT parametrizado y ordenado
        alt PostgreSQL no disponible
            DB-->>R: error de conexión
            R-->>A: CatalogoNoDisponible
            A-->>C: 503 (detalle genérico)
        else respuesta normal
            DB-->>R: filas y total
            R-->>U: entidades Evento (solo publicados) y total
            U-->>A: eventos y total
            A-->>C: 200 PaginaEventos
        end
        M->>M: entrada de bitácora con status y duration_ms
    end
```

La página Reflex sigue el mismo camino desde `EventosState.on_load` hacia `ListarEventos`, sin el
paso HTTP.

### 10. Sin caché, sin eventos de dominio y sin cambios de infraestructura

No se publican eventos en Redis Streams ni se usa el outbox: no hay cambios de estado. No se agrega
`ETag`, `Cache-Control` ni clave `catalog:*`. `docker-compose.yml`, puertos, healthchecks y
`.env.example` no cambian. El mockup `docs/mockups/catalog/events.svg` sigue el estilo de
`docs/mockups/identity/`, y el README raíz incorpora la verificación del listado.

## Risks / Trade-offs

- [Un cookie con token vencido puede hacer que las llamadas de estado de Reflex terminen en 401 por
  el middleware global] → la página no exige sesión y muestra el encabezado de visitante; se
  documenta. Cambiar el middleware global sale de este change.
- [La semilla demo convive con datos reales] → ids fijos e `ON CONFLICT DO NOTHING`; se habilita
  una opción de entorno en un change futuro si hace falta.
- [DTO con todos los sectores en cada tarjeta] → son pocos sectores en los datos demo; se revisará
  con datos reales.
- [Precios como cadena] → evita errores de `float`; el cliente convierte si necesita calcular.

## Migration Plan

Sobre un sistema ya levantado: aplicar la migración nueva al reiniciar `catalog` (el entrypoint ya
corre `reflex db migrate`); las tablas y la semilla se crean sin tocar `log_entry`. Rollback:
`reflex db downgrade` a `2f647bd02629` y luego a `a63b5652060a` (o revertir el commit y borrar `sector` y `evento` del schema
`catalog`). No hay consumidores de este catálogo, así que no hay coordinación con otros servicios.
