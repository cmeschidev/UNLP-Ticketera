# Tasks

Microservicio: `platform` (infraestructura compartida, Etapa I). No tiene capas DDD; las tareas se agrupan por componente.

## 1. Git: ramas base

- [x] 1.1 Renombrar `master` a `main` y hacer el commit inicial con `openspec/`, `.claude/`, `.opencode/` y `docs/requerimientos.pdf` (excepción de bootstrap: único commit directo a `main`); verificar con `git log main` que el commit existe
- [x] 1.2 Crear `service/platform` desde `main` y `feature/platform/etapa1-platform-base` desde `service/platform`; verificar con `git branch --show-current` que se trabaja en el feature branch

## 2. Workspace uv y archivos del repositorio

- [x] 2.1 Crear `pyproject.toml` raíz virtual (`package = false`, `members = ["services/*", "packages/*"]`, grupo `dev` con `pytest`, `testcontainers[postgres]`, `fastapi`, `httpx`), `.python-version` con `3.12` y `services/.gitkeep`; verificar que `uv sync` y `uv sync --locked` terminan sin error y que se genera `uv.lock`
- [x] 2.2 Crear `.gitignore` (`.venv/`, `logs/`, `.env`, `.web/`, `__pycache__/`, `.pytest_cache/`, artefactos de Reflex) y `.gitattributes` (`eol=lf` para `*.py`, `*.sh`, `*.yml`, `*.toml`, `Dockerfile`); verificar que, tras crear `logs/x.log`, `.env` y `.venv/`, `git status` no los muestra
- [x] 2.3 Configurar en la raíz el marcador `integration` de pytest y verificar que `uv run pytest --markers` lo lista

## 3. Compose: PostgreSQL y Redis

- [x] 3.1 Crear `docker-compose.yml` con `db` (`postgres:16-alpine`, base `ticketera`, volumen `pgdata`, healthcheck `pg_isready`, puerto `${POSTGRES_PORT:-5432}`) y `redis` (`redis:7-alpine`, volumen `redisdata`, healthcheck `redis-cli ping`, puerto `${REDIS_PORT:-6379}`), todas las variables con valor por defecto; verificar sin `.env` que `docker compose up -d --wait db redis` deja ambos `healthy`, que `redis-cli -p 6379 ping` responde `PONG` y que los datos de PostgreSQL persisten tras `down`/`up`
- [x] 3.2 Crear `.env.example` con todas las variables del compose y sus valores por defecto; verificar que con `POSTGRES_PORT=5433` en `.env` la base queda accesible en 5433 y que con `.env` copiado sin cambios el comportamiento es idéntico a no tenerlo

## 4. `ticketera-dbtools` y contenedor `db-init`

- [x] 4.1 Crear `packages/ticketera-dbtools/` (layout `src/`, dependencia `psycopg[binary]`, comando `ticketera-db`) con `tests/unit/` y `tests/integration/`; verificar que `uv sync --all-packages` lo instala y que `uv run ticketera-db --help` lista `provision`, `provision-all`, `deprovision` y `url`
- [x] 4.2 Implementar la validación de nombres de servicio y el comando `url`, con tests unitarios para nombres válidos, inválidos, reservados (`public`, `postgres`, `pg_*`) e intentos de inyección; verificar con `uv run pytest tests/unit`
- [x] 4.3 Implementar `provision` (rol, schema con el mismo dueño, `CONNECT`, `search_path`, `REVOKE` sobre `public` y la base, resolución de contraseña) con tests de integración (testcontainers) que cubran creación, idempotencia con datos existentes, tabla sin schema explícito dentro del schema propio y aislamiento (acceso a otro schema y creación en `public` denegados); verificar con `uv run pytest -m integration`
- [x] 4.4 Implementar `provision-all` (lista de `SERVICES`, vacía no hace nada, un nombre inválido termina con error indicando cuál) con tests unitarios del parseo y tests de integración de la ejecución; verificar con `uv run pytest`
- [x] 4.5 Implementar `deprovision` con `--yes` obligatorio, con tests de integración que cubran el borrado con confirmación sin afectar otros schemas y el rechazo sin confirmación; verificar con `uv run pytest -m integration`
- [x] 4.6 Agregar un test de integración con dos contenedores PostgreSQL que verifique que cambiar solo el `DATABASE_URL` de un servicio aprovisionado lo mueve a otra instancia; verificar con `uv run pytest -m integration`
- [x] 4.7 Crear `docker/platform-tools/Dockerfile` (`python:3.12-slim` + uv, `uv sync --locked --package ticketera-dbtools --no-dev`) y el contenedor `db-init` en el compose (`depends_on: db: service_healthy`, `restart: "no"`, comando `ticketera-db provision-all`); verificar con `SERVICES=demo_a,demo_b docker compose up --build --wait` que se crean ambos schemas y `db-init` termina con 0, que un reinicio conserva los datos, que con `SERVICES` vacío termina con 0 sin crear nada, y que con un nombre inválido el comando falla mostrando el nombre en el log

## 5. `ticketera-logging`

- [x] 5.1 Crear `packages/ticketera-logging/` (layout `src/`, dependencias `structlog`, `sqlalchemy`, `sqlmodel`, `psycopg[binary]`) con `tests/unit/` y `tests/integration/`; verificar que `uv run python -c "import ticketera_logging"` funciona
- [x] 5.2 Implementar la lectura de configuración (`LOG_LEVEL` con `INFO` por defecto y error ante valores inválidos, `LOG_FILE_PATH`, `LOG_TO_DB`, `DATABASE_URL` obligatoria solo con `LOG_TO_DB`) con tests unitarios de cada caso; verificar con `uv run pytest tests/unit`
- [x] 5.3 Implementar `configure_logging` y `get_logger` con el `ProcessorFormatter` y el handler de stdout, con tests unitarios de los escenarios "evento con contexto", "evento fuera de un request", "log de una librería" (`uvicorn.error`), nivel por defecto y salida a stdout; verificar con `uv run pytest tests/unit`
- [x] 5.4 Implementar el procesador de enmascarado (claves sensibles sin distinguir mayúsculas, recursivo en diccionarios y listas) con tests unitarios de campo directo y anidado; verificar con `uv run pytest tests/unit`
- [x] 5.5 Agregar el `TimedRotatingFileHandler` (ruta por defecto `logs/<servicio>.log`, crea la carpeta, rotación a medianoche UTC, `backupCount=30`) con tests unitarios de escritura, creación de carpeta, rotación (forzando `doRollover()`) y enmascarado en el archivo; verificar con `uv run pytest tests/unit`
- [x] 5.6 Implementar el modelo `LogEntry` y el `DatabaseHandler` detrás de `QueueHandler`/`QueueListener` (cola acotada, filtro del hilo del listener, aviso en `stderr` como máximo cada 60 s, `shutdown_logging()` con `atexit`), con tests unitarios de base caída (sin excepción, stdout y archivo siguen) y sin conexión con `LOG_TO_DB` desactivado; verificar con `uv run pytest tests/unit`
- [x] 5.7 Agregar tests de integración (testcontainers, schema aprovisionado con `ticketera-db`) que verifiquen la fila persistida en `log_entry` con sus columnas, el enmascarado en `payload`, el vaciado de la cola en `shutdown_logging()` y que no haya logs recursivos; verificar con `uv run pytest -m integration` dentro del paquete

## 6. Bitácora de solicitudes HTTP

- [x] 6.1 Implementar en `RequestLogMiddleware` el timer, el `request_id` (header válido, faltante o inválido; devuelto en la respuesta; aislado entre requests concurrentes), `outgoing_headers()` y `bind_user()`, con tests unitarios sobre una app FastAPI mínima con `httpx.AsyncClient`; verificar con `uv run pytest tests/unit`
- [x] 6.2 Implementar el contrato `Authenticator`/`AuthResult` y su integración en el middleware (anónimo sin credenciales, autenticado con `user_id` en la entrada y en los logs del endpoint, rechazado con 401 sin ejecutar el endpoint, anónimo sin autenticador) con tests unitarios usando un autenticador falso, incluido uno que demora 50 ms para verificar que la duración lo incluye; verificar con `uv run pytest tests/unit`
- [x] 6.3 Implementar el registro `http_request` (campos, `route` desde la ruta de FastAPI o ausente si no existe, niveles por status, excepción registrada como 500 con `error_type` y relanzada, 404, query sensible enmascarada, sin headers ni cuerpos, `exclude_paths` con `/health` y `/health/ready` por defecto y configurable) con tests unitarios de cada escenario de la spec `platform/http-request-log`; verificar con `uv run pytest tests/unit`
- [x] 6.4 Agregar un test de integración que levante la app FastAPI mínima con `LOG_TO_DB=true` contra un schema aprovisionado, haga 3 requests y verifique 3 filas `http_request` en `log_entry` con `request_id`, status y duración; verificar con `uv run pytest -m integration`
- [x] 6.5 Escribir `packages/ticketera-logging/README.md` con la API pública, las variables de entorno, cómo montar `RequestLogMiddleware` con un autenticador en una app Reflex (`api_transformer`) y cómo incluir `LogEntry` en las migraciones; verificar que el ejemplo mínimo del README se ejecuta tal cual

## 7. Documentación entregable

- [x] 7.1 Escribir `README.md` con la estructura del monorepo, la sección "Cómo levantar y verificar" (requisitos, `docker compose up --build --wait`, tabla de puertos y URLs con la convención 300N/800N, verificación de PostgreSQL, Redis y schemas, `docker compose down -v`) y la sección de desarrollo (uv, `ticketera-db`, tests); verificar ejecutando los pasos tal como están escritos
- [x] 7.2 Escribir `CONTRIBUTE.md` (branches, naming de changes por etapa, ciclo OpenSpec, un change por microservicio, cómo correr tests, cierre de etapa y tags, bitácora, sección CI marcada como pendiente de `etapa1-platform-ci`); verificar que todos los comandos que menciona existen y funcionan
- [x] 7.3 Crear `docs/bitacora.md` con el encabezado y el formato de entrada (fecha, change, etapa, resumen, decisiones, problemas); verificar que el formato coincide con el descrito en `CONTRIBUTE.md`

## 8. Verificación integral

- [x] 8.1 En un clon limpio, en una máquina o contenedor con solo Docker: `docker compose up --build --wait` sin `.env` y con `SERVICES=demo_a`, seguir "Cómo levantar y verificar" del README, y luego `docker compose down -v` y volver a levantar; verificar que todo funciona como describe el README y que tras el reset no quedan datos
- [x] 8.2 Con uv: `uv sync --locked --all-packages` y `uv run pytest` en cada paquete (unitarios e integración); verificar que todos pasan
- [x] 8.3 Ejecutar `openspec validate --specs --strict` y `openspec validate etapa1-platform-base --strict`; verificar que no hay errores

## Workflow follow-up

- Configurar el remote del repositorio (`git remote add origin ...`) antes de archivar.
- Archivar desde `feature/platform/etapa1-platform-base` con `/opsx:archive`. El commit único incluye código, tests, specs sincronizadas, la entrada en `docs/bitacora.md` y el archive. Después: `git push -u origin feature/platform/etapa1-platform-base` y `gh pr create --base service/platform`.
- Siguientes changes de la Etapa I: `etapa1-platform-ci` (GitHub Actions) y `etapa1-identity-auth`.
