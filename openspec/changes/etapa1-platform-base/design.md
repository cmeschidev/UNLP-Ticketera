# Design

## Context

- El repositorio no tiene código ni commits: solo la configuración de OpenSpec (`openspec/`, `.claude/`, `.opencode/`) y `docs/requerimientos.pdf`, sobre la rama `master`. No hay remote configurado.
- Change de la **Etapa I**, del pseudo-servicio `platform` (ver proposal.md). Se desarrolla en `feature/platform/etapa1-platform-base`, que sale de `service/platform`.
- **Microservicios / bounded contexts afectados:** ninguno. No se crean agregados ni eventos de dominio, no se agregan contratos (API o eventos) entre servicios ni endpoints, y no hay casos de uso que requieran roles. El único componente HTTP es el middleware de la bitácora, que usarán los servicios futuros.
- Requisitos: ver las specs `platform/monorepo-workspace`, `platform/service-databases`, `platform/local-deployment`, `platform/structured-logging` y `platform/http-request-log`.

## Goals / Non-Goals

**Goals:**
- Que el primer microservicio (`identity`) pueda sumarse con estos pasos:
  - agregar su carpeta en `services/`;
  - agregarlo a `SERVICES` y como contenedor en el compose;
  - llamar a `configure_logging("identity")` y montar `RequestLogMiddleware` con su autenticador.
- Que el cliente pueda levantar todo en su PC con `docker compose up --build`, sin instalar nada más que Docker.
- Que los paquetes compartidos no dependan de Reflex, para poder testearlos y usarlos en cualquier proceso Python.

**Non-Goals:**
- **CI (GitHub Actions):** va en el change `etapa1-platform-ci`, una vez que exista el remote.
- **Endpoints `/health` y `/health/ready`:** los implementa cada servicio. Este change solo fija la convención y excluye esos paths de la bitácora.
- **Validación de JWT:** el autenticador real lo provee `identity`. Acá solo se define el punto de enganche.
- **Correlación de los eventos de Reflex que viajan por websocket:** la bitácora cubre requests HTTP.
- **Outbox, eventos, cache y colas:** este change solo provee Redis en el compose.
- Mockups, plantilla de microservicios, configuración de producción, retención de `log_entry`.

## Decisions

### 1. Workspace uv con raíz virtual

`pyproject.toml` raíz con `[tool.uv.workspace] members = ["services/*", "packages/*"]` y `[tool.uv] package = false`: la raíz no es un paquete, solo agrupa. Python fijado en `.python-version` (`3.12`) y `requires-python = ">=3.12,<3.13"` en todos los miembros. Las herramientas de desarrollo comunes van en `[dependency-groups] dev` de la raíz: `pytest`, `testcontainers[postgres]`, `fastapi` y `httpx`. Los miembros se referencian entre sí con `[tool.uv.sources] <paquete> = { workspace = true }`.

`.gitattributes` fuerza `eol=lf` en `*.py`, `*.sh`, `*.yml`, `*.toml` y `Dockerfile`, para que los archivos que entran en las imágenes funcionen igual cuando se clona desde Windows.

- **Alternativa: un entorno y un lock por servicio, sin workspace.** Se descarta porque obliga a sincronizar versiones a mano (por ejemplo, la de `sqlmodel` debe coincidir con la que usa Reflex). Lo que se resigna es que dos servicios no pueden usar versiones distintas de la misma librería.

### 2. Aprovisionamiento: paquete `ticketera-dbtools` con el comando `ticketera-db`

`packages/ticketera-dbtools/` (módulo `ticketera_dbtools`, depende de `psycopg[binary]`) expone el comando `ticketera-db`. Se conecta con `POSTGRES_ADMIN_URL`.

| Comando | Qué hace |
|---|---|
| `provision <servicio> [--password P]` | Crea el rol `<servicio>` con `LOGIN` si no existe, crea `SCHEMA IF NOT EXISTS <servicio> AUTHORIZATION <servicio>`, otorga `CONNECT` sobre la base, fija `ALTER ROLE <servicio> SET search_path = <servicio>` e imprime el `DATABASE_URL`. |
| `provision-all` | Ejecuta `provision` para cada nombre de `SERVICES` (lista separada por comas). Si `SERVICES` está vacío, no hace nada. |
| `deprovision <servicio> --yes` | Ejecuta `DROP SCHEMA ... CASCADE` y `DROP ROLE`. Sin `--yes`, falla. |
| `url <servicio>` | Imprime el `DATABASE_URL` sin modificar nada. |

Para que el aislamiento no dependa de la versión de PostgreSQL, se ejecuta siempre `REVOKE ALL ON SCHEMA public FROM PUBLIC` y `REVOKE ALL ON DATABASE <db> FROM PUBLIC`, y luego se otorga `CONNECT` solo a cada rol aprovisionado.

El nombre del servicio se valida con `^[a-z][a-z0-9_]{0,62}$`, rechazando `public`, `postgres`, `information_schema` y los prefijos `pg_`. Los identificadores se arman con `psycopg.sql.Identifier`, nunca interpolando texto.

**Contraseña:**
- Si se pasa `--password`, se usa esa.
- Si no, se usa la variable `<SERVICIO>_DB_PASSWORD`.
- Si tampoco existe, se usa el nombre del servicio. Este valor es solo para uso local y está documentado en `.env.example`.

Reaprovisionar sin `--password` no cambia la contraseña existente.

**Mismo nombre en rol, schema y `search_path`.** Hace que las tablas sin schema explícito y la tabla `alembic_version` de Reflex queden en el schema del servicio sin configurar nada en Alembic.

- **Alternativa: un script suelto en `scripts/`.** Se descarta: como paquete del workspace tiene sus dependencias declaradas, sus tests en su propia carpeta, y la imagen de `db-init` lo instala con `uv sync --package ticketera-dbtools`.
- **Alternativa: SQL en `docker-entrypoint-initdb.d`.** Se descarta porque solo se ejecuta al crear el volumen; agregar un servicio después obligaría a borrar la base de todos.
- **Alternativa: `version_table_schema` y `schema=` explícito en cada modelo.** Se descarta por ser más configuración por servicio y fácil de olvidar.

### 3. `docker-compose.yml` raíz

| Contenedor | Imagen | Detalle |
|---|---|---|
| `db` | `postgres:16-alpine` | Base `ticketera`, volumen `pgdata`, healthcheck `pg_isready`, puerto `${POSTGRES_PORT:-5432}`. |
| `redis` | `redis:7-alpine` | Volumen `redisdata`, healthcheck `redis-cli ping`, puerto `${REDIS_PORT:-6379}`. |
| `db-init` | `docker/platform-tools/Dockerfile` | Ejecución única: `ticketera-db provision-all`. `depends_on: db: condition: service_healthy`, `restart: "no"`. |

Detalles:
- La imagen de `db-init` parte de `python:3.12-slim`, usa uv copiado de la imagen oficial `ghcr.io/astral-sh/uv` y ejecuta `uv sync --locked --package ticketera-dbtools --no-dev`.
- Todas las variables usan `${VAR:-default}`: credenciales de administrador, puertos, `SERVICES` (vacío por ahora) y las contraseñas por servicio. `.env.example` lista las mismas variables con los mismos valores.
- **Convención para los servicios futuros:**
  - cada uno es un contenedor con `depends_on` sobre `db-init` (`service_completed_successfully`) y `redis` (`service_healthy`);
  - healthcheck sobre `GET /health`;
  - puertos según su número de orden N: frontend Reflex en `300N` y backend/API en `800N` (`identity` = 1).

  La tabla de puertos vive en el README.
- La verificación usa `docker compose up --build --wait`, que falla si un contenedor no llega a `healthy` o si un contenedor de ejecución única termina con error.

### 4. `ticketera-logging`: structlog sobre `logging` estándar

`packages/ticketera-logging/` (layout `src/`, módulo `ticketera_logging`) depende de `structlog`, `sqlalchemy`, `sqlmodel` y `psycopg[binary]`. No depende de Reflex ni de FastAPI: el middleware es ASGI puro.

**API pública:**

| Elemento | Uso |
|---|---|
| `configure_logging(service_name)` | Lee la configuración del entorno y arma los handlers. Se llama una sola vez al iniciar. |
| `get_logger(name=None)` | Devuelve un logger de structlog. |
| `shutdown_logging()` | Detiene el `QueueListener` y vacía la cola. También se registra con `atexit`. |
| `RequestLogMiddleware(app, authenticator=None, exclude_paths=("/health", "/health/ready"))` | Bitácora HTTP (ver decisión 5). |
| `Authenticator`, `AuthResult` | Contrato del autenticador conectable. |
| `outgoing_headers()` | Headers para propagar el `request_id` a otro servicio. |
| `bind_user(user_id)` | Agrega `user_id` al contexto. |
| `LogEntry` | Modelo SQLModel de la tabla `log_entry`. |

**Pipeline.** Los loggers de structlog y los del `logging` estándar terminan en el root logger. Un único `structlog.stdlib.ProcessorFormatter` les aplica a todos los mismos procesadores, en este orden:
1. `merge_contextvars`;
2. nivel y nombre del logger;
3. `TimeStamper(fmt="iso", utc=True)`;
4. `service`;
5. enmascarado de datos sensibles;
6. `format_exc_info`;
7. `JSONRenderer`.

**Handlers en el root logger:**
- `StreamHandler(sys.stdout)`.
- `TimedRotatingFileHandler(when="midnight", utc=True, backupCount=30)` en `LOG_FILE_PATH`. Por defecto escribe en `logs/<servicio>.log` y crea la carpeta si no existe.
- Si `LOG_TO_DB` es verdadero: `QueueHandler(maxsize=10000)` → `QueueListener` → `DatabaseHandler`.

**`DatabaseHandler`:**
- Usa un engine SQLAlchemy propio, creado desde `DATABASE_URL` con `pool_size=1`, e inserta una fila por evento en `log_entry`.
- Ante cualquier excepción descarta el evento y avisa en `stderr` como máximo una vez cada 60 s.
- El `QueueHandler` ignora los registros emitidos desde el hilo del listener, para evitar recursión.

**Tabla `log_entry`.** Columnas:
- `id` (bigint identity);
- `timestamp` (timestamptz);
- `level`;
- `service`;
- `logger`;
- `event`;
- `request_id` (nullable);
- `user_id` (nullable);
- `payload` (jsonb).

Tiene índices sobre `timestamp`, `event` y `request_id`. Se define como `LogEntry(SQLModel, table=True)` sin schema: cada servicio la importa en su módulo de modelos y `reflex db makemigrations` la incluye en sus migraciones, dentro de su schema.

**Configuración:**

| Variable | Valor |
|---|---|
| `LOG_LEVEL` | Por defecto `INFO`. Un valor inválido lanza `ValueError` con la lista de valores válidos. |
| `LOG_FILE_PATH` | Ruta del archivo de log. |
| `LOG_TO_DB` | `true`/`false`/`1`/`0`. Por defecto `false`. |
| `DATABASE_URL` | Obligatoria solo con `LOG_TO_DB`. |

**Enmascarado.** Un procesador recursivo sobre diccionarios y listas reemplaza por `***` el valor de toda clave cuyo nombre, en minúsculas, esté en `password, token, access_token, refresh_token, authorization, secret, api_key`.

- **Alternativa: loguru.** Se descarta: necesita un handler de intercepción para las librerías y el contexto por request es menos cómodo.
- **Alternativa: crear la tabla con `create_all` al iniciar.** Se descarta porque saltea las migraciones del servicio.

### 5. Bitácora de solicitudes HTTP: `RequestLogMiddleware`

Un único middleware ASGI hace todo, en el orden que pide el enunciado. Así no depende del orden en que cada servicio monte varios middlewares.

1. **Timer.** `t0 = perf_counter()` al recibir el scope HTTP. Los scopes `websocket` y `lifespan` pasan sin tocarse, al igual que los paths de `exclude_paths`.
2. **`request_id`.** `clear_contextvars()`; se toma `X-Request-ID` si cumple `^[A-Za-z0-9._-]{1,128}$`, si no se genera `uuid4().hex`, y se hace `bind_contextvars(request_id=...)`.
3. **Autenticación.** Si hay `authenticator`, se llama a `await authenticator(headers)` y devuelve un `AuthResult` con `outcome` y `user_id`:
   - **`anonymous`** (no había credenciales): sigue como anónimo.
   - **`authenticated`:** hace `bind_user(user_id)` y sigue.
   - **`rejected`:** responde `401` con cuerpo JSON `{"detail": "..."}` sin llamar a la app y salta al registro.

   Sin `authenticator`, el resultado es siempre `anonymous`.
4. **Handler.** Llama a la app envolviendo `send` para capturar el status e inyectar `X-Request-ID` en los headers de la respuesta. Si la app lanza una excepción, se registra `status_code=500` y `error_type`, y la excepción se relanza para que el servidor responda 500.
5. **Registro.** `duration_ms = (perf_counter() - t0) * 1000`. Se emite el evento `http_request` con:
   - `method`, `path`, `route` (de `scope["route"].path`, que FastAPI completa al rutear, si existe), `query` (enmascarada), `status_code`, `duration_ms`, `auth`, `user_id`, `client_ip`.

   El nivel depende del status: `info` si es menor a 400, `warning` si es 4xx, `error` si es 5xx. Los headers y los cuerpos no se registran.
6. **Respuesta.** Se envía al cliente; el registro ocurre en el bloque `finally`, antes de terminar.

El autenticador es un `Protocol` (`async def __call__(headers) -> AuthResult`). `identity` publicará después uno que valida el JWT con su clave pública, probablemente en un paquete compartido `ticketera-auth`.

- **Alternativa: dos middlewares, uno para `request_id` y otro para el registro.** Se descarta: el orden entre ellos y respecto de la autenticación quedaría en manos de cada servicio, y es justo lo que el enunciado exige garantizar.
- **Alternativa: autenticar con dependencias de FastAPI por endpoint.** Se descarta como mecanismo de la bitácora porque no se mediría la autenticación ni se registrarían los 401. La autorización por rol sí queda en cada endpoint.

### 6. Documentación entregable

- **`README.md`.** Descripción breve, estructura del monorepo y la sección **"Cómo levantar y verificar"**:
  - requisitos (Docker);
  - `docker compose up --build --wait`;
  - tabla de puertos y URLs;
  - verificación con `docker compose ps`, `pg_isready`, `redis-cli ping` y los schemas aprovisionados;
  - `docker compose down -v`.

  También incluye una sección de desarrollo con uv y `ticketera-db`.
- **`CONTRIBUTE.md`.**
  - Branches (`main`, `service/*`, `feature/<servicio>/etapa<N>-...`) y naming de changes por etapa.
  - Ciclo OpenSpec (`/opsx:propose` → `/opsx:apply` → `/opsx:archive`) y regla de un change por microservicio.
  - Cómo correr los tests (`uv run pytest`, `-m "not integration"`).
  - Cierre de etapa y tags.
  - Bitácora.
  - Sección "CI" marcada como pendiente del change `etapa1-platform-ci`.
- **`docs/bitacora.md`.** Encabezado con el formato de entrada: fecha, change, etapa, resumen, decisiones y problemas. La entrada de este change se agrega al archivar.

### 7. Tests

- **Unitarios** (`packages/*/tests/unit/`):
  - validación de nombres de `ticketera-db`;
  - configuración, formato, archivo y rotación, y enmascarado del logging;
  - middleware sobre una app FastAPI mínima con `httpx.AsyncClient`, con un autenticador falso que puede aceptar, rechazar o demorar.
- **Integración** (`packages/*/tests/integration/`, `@pytest.mark.integration`):
  - PostgreSQL efímero con `testcontainers`;
  - aprovisionamiento y aislamiento;
  - `log_entry` y bitácora persistida.
- **Compose:** se verifica con `docker compose up --build --wait` sobre un clon limpio (tareas finales). Su automatización queda para el CI.

### Flujo de una solicitud con la bitácora

```mermaid
sequenceDiagram
    participant C as Cliente / otro servicio
    participant M as RequestLogMiddleware
    participant A as Authenticator (del servicio)
    participant S as Endpoint
    participant L as Logging (stdout, archivo, cola → log_entry)

    C->>M: HTTP request (X-Request-ID y Authorization opcionales)
    M->>M: t0 = perf_counter()
    M->>M: valida o genera request_id, bind_contextvars
    M->>A: authenticate(headers)
    alt rejected
        A-->>M: AuthResult(rejected)
        M-->>C: 401 + X-Request-ID
    else anonymous / authenticated
        A-->>M: AuthResult(user_id?)
        M->>M: bind_user(user_id)
        M->>S: request
        S->>L: logs del endpoint (con request_id y user_id)
        S-->>M: response (o excepción → 500)
        M-->>C: response + X-Request-ID
    end
    M->>L: http_request {status, duration_ms, auth, route, ...}
    L-->>L: stdout y archivo (sincrónico), base (asíncrono)
```

## Risks / Trade-offs

- **[La rama `main` todavía no existe: el repo está en `master` sin commits]** → La primera tarea renombra `master` a `main` y hace el commit inicial directamente en `main`. Es la única excepción a la regla, necesaria para poder crear `service/platform`.
- **[No hay remote: `git push`, `gh pr create` y el CI no pueden ejecutarse]** → Configurar el remote antes de archivar. El CI va en `etapa1-platform-ci`.
- **[El puerto 5432 o 6379 ya está ocupado en la PC del cliente]** → Puertos configurables con `POSTGRES_PORT` y `REDIS_PORT`, documentados en el README.
- **[Finales de línea CRLF al clonar en Windows rompen archivos usados dentro de las imágenes]** → `.gitattributes` con `eol=lf`. `db-init` no usa scripts de shell, solo el comando Python.
- **[`scope["route"]` no lo completan todos los routers]** → Si falta, `route` se omite y se registra el `path` crudo. Lo cubre un test.
- **[uv puede rechazar `services/*` si encuentra carpetas sin `pyproject.toml`]** → `services/` queda con solo `.gitkeep`. Si uv lo rechaza, se agrega `exclude`.
- **[Un dato sensible dentro del texto del mensaje no se detecta]** → Convención de no loguear secretos; el enmascarado es una red de seguridad.
- **[Un insert por evento puede ser lento con mucho volumen, y una base caída hace crecer la cola]** → Cola acotada con descarte y aviso. La escritura por lotes puede agregarse después sin cambiar la API.
- **[Los tests de integración requieren Docker]** → Se marcan con `integration`, y `uv run pytest -m "not integration"` corre solo los unitarios.

## Migration Plan

No aplica: es el primer change. Para revertir, ver la sección Rollback Plan de proposal.md.

## Open Questions

- Política de retención de `log_entry` (cuántos días guardar y quién la limpia): no cambia el diseño y puede definirse cuando haya servicios en uso.
