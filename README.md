<p align="center"><img src="assets/brand/logo.svg" alt="tiketeAR" width="480"></p>

# tiketeAR

Plataforma de venta de entradas para eventos (trabajo final de Tópicos II, UNLP, 2026; el
repositorio y los paquetes internos conservan el nombre de trabajo "Ticketera"). Los
requerimientos están en [`docs/requerimientos.pdf`](docs/requerimientos.pdf).

El sistema es un monorepo de microservicios en Python ([Reflex](https://reflex.dev) para la
interfaz y el backend), con PostgreSQL (un schema y un usuario por servicio) y Redis, y se
levanta completo con Docker.

## Estructura del monorepo

```text
.
├── docker-compose.yml        # sistema completo: PostgreSQL, Redis, db-init y los servicios
├── .env.example              # variables configurables y sus valores por defecto
├── pyproject.toml, uv.lock   # workspace uv (raíz virtual, sin código propio)
├── services/                 # un microservicio por carpeta (todavía ninguno)
├── assets/                   # logo, favicon y estilos comunes a todas las interfaces
├── packages/
│   ├── ticketera-assets/     # copia assets/ a la interfaz Reflex de cada servicio
│   ├── ticketera-auth/       # autenticación y autorización con los JWT de identity
│   ├── ticketera-dbtools/    # comando ticketera-db: usuario y schema por servicio
│   └── ticketera-logging/    # logging estructurado y bitácora de solicitudes HTTP
├── docker/platform-tools/    # imagen del contenedor db-init
├── docs/                     # requerimientos, bitácora de documentación y mockups
└── openspec/                 # specs y changes (flujo de trabajo en CONTRIBUTE.md)
```

## Cómo levantar y verificar

### Requisitos

Solo [Docker](https://docs.docker.com/get-docker/) con Docker Compose v2 (Docker Desktop en
Windows o macOS). No hace falta instalar Python, uv ni PostgreSQL.

### Levantar

Desde la raíz de un clon del repositorio, sin crear ni editar ningún archivo:

```bash
docker compose up --build --wait
```

El comando termina cuando PostgreSQL y Redis están `healthy` y el contenedor `db-init`
terminó de aprovisionar los servicios; falla si alguno no lo logra. La primera vez descarga las
imágenes y construye la de `db-init`, lo que puede tardar algunos minutos.

### Puertos y URLs

| Contenedor | Puerto en la máquina | Variable para cambiarlo | Acceso |
|---|---|---|---|
| `db` (PostgreSQL 16) | 5432 | `POSTGRES_PORT` | `postgresql://postgres:postgres@localhost:5432/ticketera` |
| `redis` (Redis 7) | 6379 | `REDIS_PORT` | `redis://localhost:6379` |
| `db-init` | — | — | se ejecuta una vez y termina |

Cada microservicio tendrá un número de orden N (`identity` = 1) y usará el puerto `300N` para
su interfaz Reflex y `800N` para su API (Swagger en `http://localhost:800N/docs`). Todavía no hay
microservicios; se agregan a esta tabla a medida que se incorporan.

Si un puerto ya está en uso, crear un archivo `.env` en la raíz (por ejemplo copiando
`.env.example`) con el puerto nuevo, como `POSTGRES_PORT=5433`, y volver a levantar.

### Verificar

1. Estado de los contenedores:

   ```bash
   docker compose ps -a
   ```

   `db` y `redis` aparecen como `Up ... (healthy)` y `db-init` como `Exited (0)`.

2. PostgreSQL acepta conexiones:

   ```bash
   docker compose exec db pg_isready -U postgres -d ticketera
   ```

   Responde `/var/run/postgresql:5432 - accepting connections`.

3. Redis responde:

   ```bash
   docker compose exec redis redis-cli ping
   ```

   Responde `PONG`.

4. Aprovisionamiento de los servicios. La variable `SERVICES` lista los servicios cuyo usuario
   y schema crea `db-init` (por defecto, ninguno). Para probarlo con un servicio de ejemplo:

   ```bash
   SERVICES=demo_a docker compose up --build --wait
   ```

   En PowerShell: `$env:SERVICES="demo_a"; docker compose up --build --wait`. Luego:

   ```bash
   docker compose logs db-init
   docker compose exec db psql -U postgres -d ticketera -c "\dn"
   ```

   El log de `db-init` muestra `demo_a: creado` (o `demo_a: ya existía` en los arranques
   siguientes) y su `DATABASE_URL`, y la lista de schemas incluye `demo_a` con dueño `demo_a`.

### Detener y resetear

```bash
docker compose down      # detiene el sistema y conserva los datos
docker compose down -v   # detiene el sistema y borra todos los datos (PostgreSQL y Redis)
```

Después de `docker compose down -v`, `docker compose up --build --wait` levanta el sistema como
en un clon limpio.

## Desarrollo

Para desarrollar hace falta, además, [uv](https://docs.astral.sh/uv/). Todo el repositorio es un
único workspace uv con Python 3.12:

```bash
uv sync --all-packages          # instala todos los servicios y paquetes en .venv
uv sync --locked --all-packages # igual, pero falla si uv.lock está desactualizado
```

Para agregar un servicio o paquete, crear su carpeta con su `pyproject.toml` en `services/` o
`packages/`: uv lo detecta como miembro del workspace.

### Base de datos de un servicio: `ticketera-db`

Con la base levantada (`docker compose up -d --wait db`) y la URL de administrador de
`.env.example`:

```bash
export POSTGRES_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/ticketera

uv run ticketera-db provision identity       # crea el usuario y el schema; imprime DATABASE_URL
uv run ticketera-db url identity             # imprime el DATABASE_URL sin modificar nada
uv run ticketera-db deprovision identity --yes  # borra el schema (con sus datos) y el usuario
```

Cada servicio tiene un usuario y un schema con su nombre, con permisos solo sobre ese schema,
y se conecta únicamente con su `DATABASE_URL`. La contraseña es `--password`, o la variable
`<SERVICIO>_DB_PASSWORD`, o el nombre del servicio (solo para uso local).

### Logging

Todos los servicios usan [`ticketera-logging`](packages/ticketera-logging/README.md) para el
logging estructurado y la bitácora de solicitudes HTTP.

### Autenticación

Todos los servicios validan los access tokens de `identity` y autorizan por roles con
[`ticketera-auth`](packages/ticketera-auth/README.md), configurado con las variables `AUTH_*`
de `.env.example`.

### Assets compartidos

El logo, el favicon y los estilos comunes de todas las interfaces están en
[`assets/`](assets/README.md). Cada servicio los copia a su `assets/shared/` con
[`ticketera-assets`](packages/ticketera-assets/README.md) (desde su `rxconfig.py`) y las páginas
los usan con rutas `/shared/...`. Se editan siempre en `assets/` de la raíz.

### Tests

Cada servicio y paquete corre sus tests desde su propia carpeta:

```bash
cd packages/ticketera-logging
uv run pytest                     # todos
uv run pytest -m "not integration"  # solo unitarios
uv run pytest -m integration      # solo integración (requiere Docker)
```

El flujo de trabajo (branches, OpenSpec, tests y entregas) está en
[`CONTRIBUTE.md`](CONTRIBUTE.md).
