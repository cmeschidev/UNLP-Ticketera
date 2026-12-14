# Design

## Context

- **Lo decidido:** la spec `.scratch/simulador-stress/spec.md` y el skill `locust` (`.agents/skills/locust/`)
  ya fijan lo principal:
  - Locust como motor;
  - solo APIs públicas;
  - URLs sin valores por defecto;
  - emails `sim-<corrida>-<n>@example.com`;
  - un proyecto de compose aparte;
  - el código de salida en `quitting`.
- **El dataset:** el cargador `cargar-eventos` del paquete `ticketera-eventos-ar` ya publica eventos por las
  APIs (la imagen de `db-init` lo trae).
- **El límite de login:** ya se configura con `LOGIN_INTENTOS_POR_IP`. El change está en `service/identity`,
  con el PR #244 a `dev` abierto.
- **APIs de lectura que existen:**
  - `GET /api/v1/events` de catalog es público, con `page`, `size` (hasta 100), `q`, `desde` y `hasta`;
  - `GET /api/v1/events/{id}` de catalog pide `admin` o `catalog:reader`. No es una lectura de visitante;
  - `GET /api/v1/events/{event_id}/availability` de sales es público. Es lo que lee la página de compra de
    un evento, así que hace de "detalle" para el visitante;
  - `GET /api/v1/tickets` de sales pide un token de cliente.
- **Identity:**
  - `POST /api/v1/auth/register` (201, 409 si el email existe) no tiene límite de intentos;
  - `POST /api/v1/auth/login` devuelve `access_token`, que dura 15 minutos.

## Goals / Non-Goals

**Goals:**
- Un servicio `simulador` que genera carga de navegación y de alta de usuarios, configurable desde la
  interfaz de Locust o por variables, con umbrales que deciden el código de salida.
- Escenarios testeables sin Docker (seam 1 de la spec del simulador).
- Un entorno separado documentado y protegido contra el uso por error en el entorno de trabajo.

**Non-Goals:**
- Compras, reservas, pagos, competencia por butacas y verificación de doble venta: es la fase 2.
- La comparación con y sin caché y el informe del stress test: vienen después de la caché de catalog.
- El estado para el dashboard: espera el contrato genérico de estadísticas de
  `.scratch/dashboard-de-estado/`. Cuando exista, se suma con un change propio.
- Corridas distribuidas (master/workers de Locust) y pruebas del frontend Reflex.
- Crear owners o eventos desde el simulador: los crea el cargador antes de la corrida.

## Decisions

### 1. Servicio `services/simulador`, miembro del workspace

**Estructura:**
- `pyproject.toml`, paquete `simulador`, con dependencias `locust` y `ticketera-eventos-ar` (workspace);
- `simulador/locustfile.py`, que solo conecta Locust con la lógica;
- `simulador/config.py`, `simulador/escenarios.py`, `simulador/busqueda.py` y `simulador/umbrales.py`;
- `tests/unit/`.

**Por qué:** el workspace ya toma `services/*`, así que las versiones quedan fijadas en `uv.lock` y
`ruff`/`pytest` funcionan como en el resto.

**Alternativas descartadas:**
- un paquete en `packages/`: es un proceso con contenedor propio, como los servicios;
- un locustfile suelto sin paquete: no se puede testear ni fijar versiones.

### 2. La lógica de los escenarios fuera de Locust

**Cómo:** `escenarios.py` define las tareas como funciones que reciben un cliente HTTP mínimo (un
`Protocol` con `get`/`post`, que devuelve un resultado con status y JSON y marca éxito o falla) y la
configuración. `locustfile.py` adapta `HttpUser.client` (con `catch_response=True` y `name=` por
operación) a ese protocolo.

**Tests:** usan un cliente falso que registra los pedidos y devuelve respuestas programadas.

**Por qué:** la spec pide probar qué se pide y en qué orden sin levantar Locust ni Docker.

### 3. Usuarios simulados y tareas

**`Visitante`** (anónimo, `wait_time = between(1, 5)`), con tareas con peso:

| Tarea | Peso | Qué pide |
|---|---|---|
| portada | 4 | `GET /api/v1/events?page=1&size=20` |
| página siguiente | 2 | `GET /api/v1/events?page=N&size=20`, con N entre 2 y 5 |
| búsqueda | 3 | `GET /api/v1/events?q=<texto>&size=20` |
| detalle | 3 | un listado y después `GET /api/v1/events/{id}/availability` en sales para un id elegido al azar del listado |

- Un listado vacío no es falla, y en ese caso no se pide detalle.
- El detalle 404 de sales **sí** es falla: el evento está publicado en catalog y sales debería tenerlo.

**`ClienteNuevo`** (`between(1, 5)`):
- en `on_start` se registra y después inicia sesión;
- si cualquiera de los dos falla, marca la falla y lanza `StopUser`;
- sus tareas son las del visitante más "mis entradas" (`GET /api/v1/tickets`, peso 1) con el token;
- ante un 401 en un pedido autenticado, vuelve a iniciar sesión una vez y repite el pedido.

**Nombres en las métricas:** las operaciones se agrupan por nombre (`catalog portada`, `catalog búsqueda`,
`sales detalle`, `identity registro`…) para no tener una fila por URL.

**Pesos entre clases:** se leen de `SIM_PESO_VISITANTE` (9) y `SIM_PESO_CLIENTE` (1) y se asignan al
atributo `weight` de cada clase al importar el locustfile.

### 4. Configuración por variables

**URLs (obligatorias, sin valor por defecto):** `SIM_IDENTITY_API`, `SIM_CATALOG_API` y `SIM_SALES_API`. Si
falta alguna, el arranque falla nombrándola.

**Opcionales:**

| Variable | Valor por defecto |
|---|---|
| `SIM_CORRIDA` | se genera |
| `SIM_P95_MS` | 1000 |
| `SIM_MAX_ERRORES` | 0,01 |
| `SIM_BUSQUEDAS_SIN_RESULTADO` | 0,1 |
| `SIM_TIMEOUT_S` | 10 |

**Validación:** los valores inválidos (no numéricos, negativos o fuera de rango) fallan al arrancar con
el nombre de la variable, igual que los settings de los servicios.

**Usuarios, tasa, duración y modo:** son las variables nativas de Locust (`LOCUST_HEADLESS`,
`LOCUST_USERS`, `LOCUST_SPAWN_RATE`, `LOCUST_RUN_TIME`), sin capa propia.

### 5. Identificador de corrida y emails

**Cómo:** el entrypoint del contenedor fija `SIM_CORRIDA` si no viene (8 hex) y lo usa en los nombres de
los archivos de resultados, para que emails y archivos compartan el id. Los emails son
`sim-<corrida>-<n>@example.com`, con `n` como contador por proceso y un sufijo aleatorio corto para
evitar choques. El nombre es `Sim <corrida>`.

**Contraseña:** aleatoria por usuario, se guarda solo en memoria.

### 6. Términos de búsqueda

**De dónde salen:** al importar, `busqueda.py` abre el SQLite versionado con el `Lector` de
`ticketera-eventos-ar` (solo lectura) y arma una lista de artistas, nombres de lugares y ciudades.

**Textos sin resultados:** con la probabilidad `SIM_BUSQUEDAS_SIN_RESULTADO` se usa un texto que no está en
el dataset (`zzz-<corrida>-<n>`).

**Tests:** la elección recibe un `random.Random` para que sea determinista.

### 7. Umbrales y código de salida

**Cómo:** `umbrales.py` tiene una función pura `evaluar(total_requests, fallas, p95_ms, umbrales)`, que
devuelve si pasó y la lista de motivos. Un listener de `events.quitting` la llama con
`environment.stats.total`, loguea el resultado y fija `environment.process_exit_code` (0 o 1).

**Corrida sin requests:** no pasa.

**Dónde vale:** en los dos modos. En modo con interfaz el código importa poco, pero el log queda.

### 8. Contenedor y modos

**Imagen:** `services/simulador/Dockerfile`, con base `python:3.12-slim` y uv. Instala con
`uv sync --locked --package simulador --no-dev`, igual que `docker/platform-tools`, y se construye desde la
raíz.

**Entrypoint (`entrypoint.sh`):**
1. exige `SIM_ENTORNO=simulador`, que solo define el archivo de entorno del simulador. Sin esa variable, no
   arranca y explica cómo levantar el entorno separado. Es la protección contra correrlo en el proyecto
   `ticketera`;
2. fija `SIM_CORRIDA`;
3. corre `locust -f /app/services/simulador/simulador/locustfile.py`. Si `LOCUST_HEADLESS=true`, agrega
   `--csv /resultados/<corrida> --html /resultados/<corrida>.html`.

**Resultados:** van a un bind mount `./resultados-simulador` en la raíz, ignorado por git.

### 9. Compose y entorno separado

**Servicio `simulador` en `docker-compose.yml`:**
- `profiles: ["simulador"]`;
- build del Dockerfile;
- puerto `"127.0.0.1:${SIMULADOR_PORT:-8089}:8089"`;
- `SIM_IDENTITY_API: http://identity:8001`, `SIM_CATALOG_API: http://catalog:8002` y
  `SIM_SALES_API: http://sales:8003` (las URLs internas, como `db-init`);
- `SIM_ENTORNO: ${SIM_ENTORNO:-}` y el resto de `SIM_*`/`LOCUST_*` desde el archivo de entorno;
- `depends_on` de identity, catalog y sales `service_healthy`;
- `restart: "no"`;
- sin healthcheck: en modo sin interfaz termina solo.

**`simulador.env.example` (raíz):**
- `SIM_ENTORNO=simulador`;
- `COMPOSE_PROJECT_NAME=ticketera-sim`, que hay que verificar con Compose. Si no tiene precedencia sobre
  `name:`, se documenta `-p ticketera-sim` como obligatorio;
- los puertos corridos 10000 (15432, 16379, 13001–13005, 18001–18005, 18025, 18089);
- `LOGIN_INTENTOS_POR_IP=100000`, porque todos los usuarios simulados salen de la misma IP del contenedor;
- `DEMO_DATA=false`;
- los `LOCUST_*` y `SIM_*` comentados con sus valores típicos.

**Flujo documentado:**

```bash
cp simulador.env.example simulador.env
docker compose -p ticketera-sim --env-file simulador.env up --build --wait
docker compose -p ticketera-sim --env-file simulador.env run --rm db-init cargar-eventos --eventos 500
docker compose -p ticketera-sim --env-file simulador.env --profile simulador up --build simulador
# interfaz en http://127.0.0.1:18089; reset:
docker compose -p ticketera-sim --env-file simulador.env --profile simulador down -v
```

### Servicios, contratos y roles

| Servicio | Endpoint | Rol | Si falla |
|---|---|---|---|
| identity | `POST /api/v1/auth/register` | anónimo | falla registrada, el usuario simulado se detiene |
| identity | `POST /api/v1/auth/login` | anónimo | falla registrada, el usuario simulado se detiene |
| catalog | `GET /api/v1/events` | anónimo | falla registrada, la tarea termina |
| sales | `GET /api/v1/events/{id}/availability` | anónimo | falla registrada |
| sales | `GET /api/v1/tickets` | `customer` | tras un 401, un nuevo login y un reintento |

- Todas las interacciones son HTTP síncronas, con timeout `SIM_TIMEOUT_S`.
- No hay contratos nuevos ni cambiados entre servicios, ni agregados o eventos de dominio nuevos.
- No hay caché nueva.
- El único estado que el simulador deja en los servicios son los usuarios `sim-*` que crea, y no se borran:
  se resetea el entorno.

```
Visitante ──GET /events──▶ catalog
    └──────GET /events/{id}/availability──▶ sales
ClienteNuevo ──register/login──▶ identity ──(token)──▶ GET /tickets ──▶ sales
                                     ▲ 401 → login otra vez (una vez)
```

## Risks / Trade-offs

- **Correr contra el entorno de trabajo por error.** Mitigación: `SIM_ENTORNO` solo está en
  `simulador.env`, el entrypoint lo exige y el README marca el `-p`.
- **El simulador comparte la máquina con los servicios.** Mide latencias de punta a punta en una sola
  máquina, no capacidad de producción. El informe lo debe aclarar.
- **Desfase entre catalog y sales.** Justo después de cargar, sales puede no tener todavía un evento recién
  publicado y responder 404. Se documenta esperar a que termine la carga y la replicación antes de correr.
  Un 404 sostenido es un hallazgo, no ruido.
- **Locust en un contenedor de una CPU.** Un proceso de Locust satura cerca de unos cientos de usuarios. Si
  hace falta más, se suman workers en otro change.
- **Usuarios `sim-*` en la base de identity.** Crecen con cada corrida. Es aceptable en un entorno que se
  resetea.
- **Bind mount de resultados en Windows.** Los finales de línea y los permisos pueden variar. Los CSV se
  leen igual.
