# Design

## Context

- **Lo decidido:** la spec `.scratch/dashboard-de-estado/spec.md` ya fija casi todo y no se reabre:
  - origen por HTTP con token de servicio;
  - contrato genérico en `packages/`;
  - acceso solo para `admin`;
  - refresco cada 30 s con botón;
  - un servicio caído no tira el panel;
  - contenedor separado de identity, con `depends_on`.

  Quedaban para el propose el nombre del rol, la ruta, los timeouts, el comportamiento ante fallas y
  dónde va la caché.
- **Ningún servicio publica estadísticas todavía.** Todos exponen `GET /health/ready`, sin token, con
  `{status, database, redis}`: 200 si están listos y 503 con el mismo cuerpo si no.
- **`ticketera-auth` ya ofrece lo necesario:**
  - `require_roles` para la API;
  - `resolve_page_session` para las páginas Reflex;
  - `ServiceTokenProvider`, con renovación y espera tras falla, para el token de servicio.
- **Identity crea los clientes de servicio** desde `SERVICE_CLIENTS` y `SERVICE_CLIENT_<X>_ROLES|SECRET`.
- **`ticketera-ui`** muestra "Dashboard" en el menú con `TICKETERA_MENU_DASHBOARD=true` y
  `TICKETERA_DASHBOARD_UI_URL`, que hoy vale `:3006`.
- **`recommendations`** (rama `service/recommendations`, todavía fuera de `dev`) ya usa N = 6
  (`:3006`/`:8006`).

## Goals / Non-Goals

**Goals:**
- El contrato compartido, para que cada servicio pueda publicar sus estadísticas en su propio change.
- Un panel útil desde el primer día: salud y dependencias de todos los servicios aunque ninguno publique
  estadísticas todavía.
- Tolerancia a fallas (timeouts, formatos inválidos, identity caída) y caché para no cargar a los
  servicios.

**Non-Goals:**
- El endpoint `/api/v1/estadisticas`, las métricas y el mini dashboard de cada servicio.
- Las métricas por owner y el dashboard del owner.
- El estado del simulador: cuando haya contrato, se suma en un change propio.
- Historia, gráficos, alertas y métricas de rendimiento.
- Validar `<servicio>:stats_reader` en los servicios: lo hace cada uno al publicar.

## Decisions

### 1. Paquete `ticketera-estadisticas`

Modelos Pydantic:
- `EstadoServicio(servicio, version, salud, calculado_en, dependencias, indicadores)`;
- `Dependencia(nombre, tipo, estado, detalle?)`;
- `Indicador`, como unión discriminada por `tipo`:
  - `Numero(clave, etiqueta, valor: float | None, unidad?, nota?)`;
  - `Tabla(clave, etiqueta, columnas, filas)`.

Validaciones:
- las celdas de una fila coinciden con las columnas;
- las claves de los indicadores no se repiten;
- `calculado_en` tiene zona horaria y se normaliza a UTC.

Constantes: `RUTA = "/api/v1/estadisticas"` y `rol_lector(servicio) -> f"{servicio}:stats_reader"`.

Helper `roles_de_lectura(servicio)`, que devuelve `("admin", f"{servicio}:admin")`. Los servicios lo usan
con `require_roles(..., servicios=True)` más el rol del lector, así la autorización es igual en todos.

**Alternativa descartada:** poner el contrato dentro de `ticketera-auth` o de `ticketera-ui`. Ninguno de
los dos es dueño del formato, y el simulador lo va a necesitar sin Reflex.

### 2. Servicio `dashboard` (N = 7)

**Puertos:** `:3007` (Reflex) y `:8007` (FastAPI), en el mismo proceso, como los demás servicios. El
6 lo usa `recommendations`.

**Sin base ni Redis:**
- `/health/ready` responde 200 si el proceso está listo. No depende de otros servicios: el dashboard
  tiene que seguir mostrándose cuando ellos caen;
- no pasa por `db-init`, que aprovisiona bases por servicio.

**Capas:**
- `domain`: el panel, el resultado por servicio y el motivo de no disponible;
- `application`: el caso de uso `ArmarPanel`, con un puerto `FuenteDeServicio`;
- `infrastructure`: el cliente httpx a los servicios y a Mailpit, la caché y el token;
- `presentation`: la API y la página Reflex.

### 3. Qué consulta por servicio

| Consulta | Auth | Da | Ante falla |
|---|---|---|---|
| `GET {url}/health/ready` | ninguna | salud (`ok` si 200, `degradado` si 503 con cuerpo válido) y dependencias `postgres`/`redis` desde `database`/`redis` | timeout o error de conexión → servicio **no disponible** (`timeout` o `error de conexión`) |
| `GET {url}/api/v1/estadisticas` | Bearer del token de servicio | indicadores (y versión y dependencias extra del contrato) | 404 → "todavía no publica estadísticas"; 401/403/5xx → `error HTTP <código>`; JSON inválido → `formato inválido`; sin token → `sin token de servicio`. La salud no cambia |
| `GET {MAILPIT_URL}/readyz` | ninguna | dependencia `mail` (tipo `smtp`) | `caido` con el motivo |

- Las dos consultas de un servicio van en paralelo, y todos los servicios también (`asyncio.gather`).
  Cada consulta tiene un timeout de `DASHBOARD_TIMEOUT_SEGUNDOS` (3 s), con el DNS incluido: se usa
  `asyncio.wait_for` además del timeout de httpx.
- Ante un 401 de estadísticas, se invalida el token y se reintenta una vez, igual que otros clientes de
  servicio.
- **Token de servicio:** `ServiceTokenProvider.from_env()` con el cliente `dashboard`. Si identity no
  responde, `ServiceTokenUnavailable` → `sin token de servicio`. La salud de identity se ve igual, por su
  `/health/ready`.

### 4. Caché en memoria con una sola consulta en vuelo

**Dónde:** un dict por servicio en el proceso: `{resultado, obtenido_en, tarea_en_vuelo}`. Redis no
suma: hay una sola réplica, y el panel tiene que seguir andando si Redis cae.

**Plazo:** el TTL es `DASHBOARD_CACHE_SEGUNDOS` (25), apenas menos que el refresco de 30 s, así cada
refresco automático trae datos nuevos. Los resultados de no disponible también se cachean.

**Una sola consulta en vuelo:** si un admin pide el panel mientras otro espera la consulta de un servicio
lento, los dos esperan la misma `asyncio.Task`. Diez admins generan una sola consulta por servicio.

**Refresco forzado:** `refrescar=true` descarta lo guardado, pero se suma a una tarea que ya esté en
vuelo, para que el botón no multiplique las consultas.

### 5. API

`GET /api/v1/panel?refrescar=false`:
- autorización con `require_roles("admin")`: 401 sin sesión y 403 a otros roles;
- respuesta `PanelOut`:
  - `generado_en`;
  - `mail` con estado, motivo y momento;
  - `servicios[]` con:
    - `nombre`, `url`, `disponible`, `motivo?`, `salud?` y `dependencias[]`;
    - `indicadores` (lista del contrato), `indicadores_motivo?` y `obtenido_en`.

  Los errores siguen el formato `{"code", "message"}` de los demás servicios.

**Rechazo temprano:** la autorización se resuelve antes de consultar nada. Un 403 no genera tráfico a
los servicios.

### 6. Página

**Acceso:** página Reflex `/` con `resolve_page_session`. Un usuario que no es admin ve "sin permiso".
Si no se puede validar la sesión, la página lo dice, como en los demás servicios.

**Datos:** el State llama al caso de uso `ArmarPanel` directamente, sin pasar por HTTP a sí mismo, con
el mismo contenedor que la API.

**Contenido:**
- una tarjeta por servicio, con su salud, sus dependencias en chips y la hora de cada dato;
- los números como cifras grandes con su unidad y su nota;
- las tablas como tablas;
- un aviso cuando un servicio no está disponible, con su motivo.

**Refresco:** cada 30 s con `rx.moment` en intervalo o un evento en segundo plano, más el botón
"Refrescar" (con `refrescar=true`).

**Diseño:** el tema oscuro de tiketeAR y el menú de usuario compartido.

### 7. Configuración

| Variable | Por defecto | |
|---|---|---|
| `DASHBOARD_SERVICIOS` | `identity=http://identity:8001,catalog=http://catalog:8002,sales=http://sales:8003,payments=http://payments:8004,notifications=http://notifications:8005` | `nombre=url` por coma; un valor mal formado impide arrancar |
| `DASHBOARD_MAILPIT_URL` | `http://mailpit:8025` | vacío = sin chequeo del mail |
| `DASHBOARD_TIMEOUT_SEGUNDOS` | 3 | positivo |
| `DASHBOARD_CACHE_SEGUNDOS` | 25 | positivo |
| `SERVICE_CLIENT_ID`/`_SECRET`, `AUTH_*` | como los demás servicios | |

**En identity:**
- `SERVICE_CLIENTS` suma `dashboard`;
- `SERVICE_CLIENT_DASHBOARD_SECRET=dev-dashboard-secret-change-me`;
- `SERVICE_CLIENT_DASHBOARD_ROLES=identity:stats_reader,catalog:stats_reader,sales:stats_reader,payments:stats_reader,notifications:stats_reader`.

Identity valida los roles de servicio solo por su forma (`<a>:<b>` en minúsculas, dígitos y guion
bajo), así que acepta `stats_reader` sin cambios.

**En el compose:**
- `x-ui` pasa a `TICKETERA_DASHBOARD_UI_URL=http://localhost:${DASHBOARD_UI_PORT:-3007}` y
  `TICKETERA_MENU_DASHBOARD=true`;
- `AUTH_ALLOWED_ORIGINS` ya incluye `:3007`.

### Servicios, contratos y roles

| Interacción | Tipo | Rol | Si falla |
|---|---|---|---|
| dashboard → `/health/ready` de cada servicio | sync HTTP | ninguno | no disponible con su motivo |
| dashboard → `/api/v1/estadisticas` de cada servicio | sync HTTP | `<servicio>:stats_reader` (token de servicio) | indicadores no disponibles con su motivo |
| dashboard → identity `/oauth/token` | sync HTTP | cliente `dashboard` | `sin token de servicio` |
| dashboard → Mailpit `/readyz` | sync HTTP | ninguno | mail `caido` |
| admin → `GET /api/v1/panel` | sync HTTP | `admin` | 401/403 |

```
admin ──GET /api/v1/panel──▶ dashboard ──(caché 25 s, una consulta en vuelo)──┐
                                │                                            │
                                ├─▶ identity /oauth/token (token de servicio)│
                                ├─▶ {svc}/health/ready ──────────────────────┤ en paralelo,
                                ├─▶ {svc}/api/v1/estadisticas (Bearer) ──────┤ 3 s cada una
                                └─▶ mailpit /readyz ─────────────────────────┘
```

- No hay contratos de eventos, agregados ni concurrencia sobre datos: el dashboard no guarda nada.
- El contrato nuevo entre servicios es `GET /api/v1/estadisticas`, que este change define y que todavía
  no implementa ningún servicio.

### 8. Compose y demo

**Servicio `dashboard`:**
- build `services/dashboard/Dockerfile`;
- puertos `${DASHBOARD_UI_PORT:-3007}:3007` y `${DASHBOARD_API_PORT:-8007}:8007`;
- healthcheck con `curl /health/ready`;
- `depends_on` de identity sana.

No depende de los demás servicios: los consulta en vivo y los muestra caídos si no están.

**Demo:** con el sistema levantado, `admin@ticketera.local` entra a `http://localhost:3007` y ve:
- los cinco servicios sanos con `postgres` y `redis` en `ok`;
- el mail en `ok`;
- en cada servicio, "todavía no publica estadísticas".

## Risks / Trade-offs

- **Un panel con poca información al principio:** solo salud y dependencias hasta que cada servicio
  publique sus estadísticas. Es aceptable: el contrato queda listo y cada servicio lo suma en su change.
- **Roles `stats_reader` sin uso:** el cliente de servicio tiene roles que todavía no valida nadie. Es
  inocuo: identity los acepta por su forma.
- **Choque de puertos y de compose con `recommendations`:** el que entre segundo a `dev` resuelve
  `SERVICES`, `SERVICE_CLIENTS` y el menú. Se documenta en el PR.
- **Caché por proceso:** con más de una réplica cada una tendría la suya. No aplica, porque hay una
  sola.
- **`/health/ready` como contrato implícito:** hoy los cinco servicios devuelven el mismo `ReadyOut`
  (`status`, `database`, `redis`). El dashboard toma esos campos si están y no inventa los que falten,
  para tolerar un servicio nuevo que informe menos.
