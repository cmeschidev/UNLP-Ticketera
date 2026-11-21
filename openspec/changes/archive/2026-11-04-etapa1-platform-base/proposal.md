# Proposal

## Why

El repositorio está vacío y todos los microservicios de la Ticketera (empezando por `identity`) van a necesitar la misma base: un workspace uv común, una base PostgreSQL con un schema aislado por servicio, Redis, un logging estructurado uniforme y la bitácora de solicitudes HTTP. Además, cada entrega debe poder levantarse completa en la PC del cliente solo con Docker. Construir esa base primero, como pseudo-servicio `platform`, evita que cada servicio la resuelva a su manera y que después haya que unificar.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre:
- **Arquitectura de microservicios:** la base para el despliegue independiente (un contenedor por servicio en un compose común) y una base de datos aislada por servicio.
- **Bitácora de solicitudes HTTP con medición de tiempos:** el middleware compartido que la implementa. La autenticación se conecta en el change de `identity`.
- **Entregables:** `CONTRIBUTE.md` (salvo la parte de CI) y la bitácora de documentación.

## What Changes

- Crear el monorepo como **workspace uv** en la raíz (`pyproject.toml`, `uv.lock`, versión de Python fijada), con miembros en `services/*` y `packages/*`.
- Agregar archivos de repositorio:
  - `.gitignore` (incluye `logs/`, `.env`, `.venv` y artefactos de Reflex);
  - `.gitattributes`;
  - `.env.example`, con las variables que se pueden cambiar.
- Agregar un **`docker-compose.yml` raíz** que levanta el sistema completo con `docker compose up --build`, solo con Docker y sin editar archivos. Incluye:
  - **PostgreSQL** y **Redis**, con healthchecks;
  - un contenedor **`db-init`** que se ejecuta una vez y aprovisiona los servicios declarados;
  - valores por defecto en todas las variables, de modo que el `.env` es opcional.
- Crear el paquete **`packages/ticketera-dbtools`** (comando `ticketera-db`), que, de forma idempotente, crea para un servicio su usuario y su schema con privilegios solo sobre ese schema, los elimina con confirmación, e informa su `DATABASE_URL`.
- Crear el paquete **`packages/ticketera-logging`** con structlog sobre `logging` estándar:
  - logs JSON a stdout, a un archivo rotado diario y a la tabla `log_entry` del schema del servicio (de forma asíncrona);
  - enmascarado de datos sensibles;
  - el **middleware de la bitácora de solicitudes HTTP**: timer, `X-Request-ID`, punto de enganche para la autenticación, registro del resultado y la duración;
  - un helper para propagar el `request_id` a otros servicios.
- Documentación:
  - `README.md` con la sección "Cómo levantar y verificar";
  - `CONTRIBUTE.md` con el flujo de trabajo (branches, etapas, ciclo OpenSpec, tests);
  - `docs/bitacora.md` con su formato.
- Crear los branches `main`, `service/platform` y `feature/platform/etapa1-platform-base`.

No se crea ningún microservicio en este change; `identity` será el siguiente. El CI (GitHub Actions) va en un change aparte, `etapa1-platform-ci`, que requiere un remote en GitHub.

## Capabilities

### New Capabilities

- `platform/monorepo-workspace`: estructura del monorepo y workspace uv que agrupa servicios y paquetes compartidos, y cómo se instala y ejecuta todo desde la raíz.
- `platform/service-databases`: base PostgreSQL local y aprovisionamiento aislado de un schema y un usuario por servicio.
- `platform/local-deployment`: arranque del sistema completo con Docker en cualquier PC, con valores por defecto, orden de arranque, aprovisionamiento automático y reset.
- `platform/structured-logging`: logging estructurado común a todos los servicios (formato, campos, destinos, correlación por `request_id` y protección de datos sensibles).
- `platform/http-request-log`: bitácora de solicitudes HTTP con medición de tiempos, común a todos los servicios.

### Modified Capabilities

(ninguna)

## Impact

- **Código nuevo:**
  - `pyproject.toml` raíz;
  - `docker-compose.yml` y la imagen de `db-init`;
  - `packages/ticketera-dbtools/` y `packages/ticketera-logging/`;
  - `README.md`, `CONTRIBUTE.md` y `docs/bitacora.md`.
- **Dependencias:**
  - de los paquetes: `structlog`, `sqlalchemy`, `sqlmodel`, `psycopg`;
  - de desarrollo: `pytest`, `testcontainers[postgres]`, `fastapi` y `httpx` (para testear el middleware);
  - imágenes: `postgres:16-alpine` y `redis:7-alpine`.
- **Sistemas:**
  - para usar el sistema solo hace falta Docker;
  - para desarrollar, además, uv.
- **Servicios futuros:**
  - todos dependerán de `ticketera-logging` (logging y bitácora HTTP);
  - se aprovisionarán con `ticketera-db`;
  - se agregarán al compose raíz.

## Rollback Plan

- Al ser el primer change y no tener consumidores, revertir es cerrar el PR sin merge o revertir el merge commit en `service/platform`.
- En una máquina donde ya se levantó: `docker compose down -v` elimina los contenedores y los volúmenes de PostgreSQL y Redis; no hay datos productivos.
- Si un servicio ya fue aprovisionado en otra base, `ticketera-db deprovision <servicio> --yes` elimina su usuario y su schema.
