# Tasks

Microservicio: `payments` (Etapa I, N = 4). Branch: `feature/payments/etapa1-payments-base`,
apilada sobre `feature/sales/etapa1-sales-base` (`service/payments` todavía no tiene los changes de platform ni de
identity).

## 1. Proyecto y configuración

- [x] 1.1 Crear `services/payments/` (proyecto uv del workspace con `reflex[db]==0.11.0`, `redis`, `ticketera-assets`, `ticketera-auth` y `ticketera-logging`; grupo dev con `testcontainers` y `ticketera-dbtools`), `rxconfig.py` (puertos 3004/8004, URLs por variables, `sync_shared_assets`) y `.gitignore` (con `assets/shared/`); verificar que `uv sync --all-packages` lo instala y que `uv.lock` se actualizó
- [x] 1.2 Crear las capas `domain/`, `application/`, `infrastructure/` y `presentation/` con su responsabilidad documentada, `settings.py` y `container.py` perezoso con un único proveedor de claves; escribir tests unitarios de `load_settings` (valores por defecto y variables); verificar con `uv run pytest tests/unit`

## 2. API

- [x] 2.1 Implementar la app FastAPI (`create_app`) con `RequestLogMiddleware` y el autenticador del contenedor, `GET /health`, `GET /health/ready` y `GET /api/v1/sesion`. Escribir tests unitarios del OpenAPI (endpoints, tags, modelos y errores documentados), de `/docs`, de `/api/v1/sesion` (token válido en header y cookie, sin token, malformado, vencido, firma ajena y sin claves de identity) y de `/health/ready` sin base o sin Redis; verificar con `uv run pytest tests/unit`

## 3. Interfaz

- [x] 3.1 Implementar la página `/` con `InicioState` (sesión con `resolve_page_session`), encabezado con el logo compartido, link a "Mi cuenta" y logout nativo a identity, y la app con el favicon y `ticketera.css`. Escribir tests unitarios del State (con sesión, sin sesión, después de renovar e identity no disponible) y de que `rxconfig.py` sincroniza los assets compartidos; verificar con `uv run pytest tests/unit`

## 4. Base de datos

- [x] 4.1 Copiar el entorno de Alembic de identity y escribir la migración inicial (`log_entry`). Escribir tests de integración (testcontainers, aprovisionando con `ticketera-db`) de que `reflex db migrate` crea `log_entry` y `alembic_version` en el schema `payments` sin tablas en `public` y de que migrar dos veces no hace nada, y de `/health/ready` y `/api/v1/sesion` con PostgreSQL y Redis reales (incluido Redis detenido); verificar con `uv run pytest -m integration`

## 5. Contenedor y documentación

- [x] 5.1 Crear el Dockerfile (con `assets/` compartidos y el frontend compilado en el build), `entrypoint.sh` y el `reflex.lock` del frontend; agregar el contenedor `payments` a `docker-compose.yml` (puertos, variables `AUTH_*`, logs, healthcheck y dependencias de `db-init`, `db` y `redis`), `payments` a `SERVICES` y `PAYMENTS_DB_PASSWORD` a `db-init`, y las variables en `.env.example`; verificar que `docker compose build payments` termina bien
- [x] 5.2 Agregar `payments` al `README.md` (estructura, puertos y un paso de verificación) y crear `services/payments/README.md`; verificar que los enlaces apuntan a archivos existentes
- [x] 5.3 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar: `payments` `healthy` y `db-init` `Exited (0)`; `/health/ready` y `/docs` en `:8004`; `/api/v1/sesion` con el token del admin demo devuelve sus roles; `http://localhost:3004/` sin sesión redirige al login de identity y, después de iniciar sesión, muestra el usuario; `/shared/brand/logo.svg` en `:3004` responde
- [x] 5.4 Ejecutar `openspec validate etapa1-payments-base --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` y archivar con `/opsx:archive etapa1-payments-base`.
- Abrir el PR de `feature/payments/etapa1-payments-base` contra `service/payments`.
