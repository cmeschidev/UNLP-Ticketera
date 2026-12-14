# simulador

Simulador de carga de tiketeAR. Usa [Locust](https://locust.io) para generar actividad repetible sobre
las **APIs públicas** de los servicios, como lo haría la gente: nunca escribe en las bases ni usa
credenciales de admin o de servicio. Es la base del stress test de la Etapa II.

Esta es la **fase 1**: navegación del catálogo y alta de usuarios. Las compras, los pagos, la competencia
por butacas y la comparación con y sin caché llegan en la fase 2 (ver `.scratch/simulador-stress/spec.md`).

## Usuarios simulados

| Usuario | Peso por defecto | Qué hace |
|---|---|---|
| `Visitante` | 9 (`SIM_PESO_VISITANTE`) | anónimo: portada, páginas siguientes, búsquedas y detalle de eventos |
| `ClienteNuevo` | 1 (`SIM_PESO_CLIENTE`) | se registra, inicia sesión, navega como el visitante y consulta sus entradas |

Con un peso en 0, ese usuario no se usa. Cada usuario espera entre 1 y 5 segundos entre tareas.

| Tarea | Peso | Request (nombre en las métricas) |
|---|---|---|
| portada | 4 | catalog `GET /api/v1/events?page=1&size=20` (`catalog portada`) |
| página siguiente | 2 | catalog `GET /api/v1/events?page=2..5` (`catalog página siguiente`) |
| búsqueda | 3 | catalog `GET /api/v1/events?q=<texto>` (`catalog búsqueda`) |
| detalle | 3 | la portada y después sales `GET /api/v1/events/{id}/availability` de un evento listado (`sales detalle`) |
| mis entradas (solo `ClienteNuevo`) | 1 | sales `GET /api/v1/tickets` con el token (`sales mis entradas`) |

Detalles de cada tarea:

- **Detalle:** es la disponibilidad pública de sales, lo que lee la página de compra. El detalle de
  catalog pide `admin` o `catalog:reader`, así que no es una lectura de visitante.
- **Búsquedas:**
  - salen del dataset de `ticketera-eventos-ar` (artistas, lugares y ciudades);
  - con la proporción `SIM_BUSQUEDAS_SIN_RESULTADO` se usa un texto que no coincide con nada (`zzz-<corrida>-<n>`);
  - un listado vacío cuenta como éxito.
- **Registro:**
  - usa emails `sim-<corrida>-<n>-<sufijo>@example.com`, un dominio reservado que nunca llega a nadie;
  - si el registro o el login fallan, ese usuario se detiene y la corrida sigue con los demás.
- **Token vencido:** el token dura 15 minutos. Ante un 401 en "mis entradas", el cliente inicia sesión
  otra vez y repite el pedido una vez. El primer 401 aparece como `sales mis entradas [401, nuevo login]`
  y no cuenta como falla.
- **Errores:** un error o un timeout de un servicio cuenta como falla del request. No corta la corrida.

## Entorno separado

El simulador nunca corre contra el entorno de trabajo:

- es un servicio del compose bajo el perfil `simulador`;
- corre en su propio proyecto (`ticketera-sim`) con `simulador.env`, que:
  - corre los puertos 10000;
  - sube el límite de login por IP (todos los usuarios simulados salen de la misma IP);
  - no carga datos de demo;
  - define `SIM_ENTORNO=simulador`, sin la cual el contenedor no arranca.

Desde la raíz del repo:

```bash
cp simulador.env.example simulador.env
# 1. Levantar el sistema en el proyecto ticketera-sim
docker compose -p ticketera-sim --env-file simulador.env up --build --wait
# 2. Cargar eventos del dataset por las APIs y esperar un minuto (sales los copia de catalog cada 60 s)
docker compose -p ticketera-sim --env-file simulador.env run --rm db-init cargar-eventos --eventos 500
# 3. Arrancar el simulador con su interfaz web: http://127.0.0.1:18089
docker compose -p ticketera-sim --env-file simulador.env --profile simulador up --build simulador
```

En la interfaz se eligen los usuarios, la tasa de arranque y la duración, y se ven en vivo los requests
por segundo, las latencias y las fallas de cada operación. La interfaz solo se publica en `127.0.0.1`.

`simulador.env` define `COMPOSE_PROJECT_NAME=ticketera-sim`, así que aun sin `-p` no se toca el proyecto
`ticketera`. Para empezar de cero:

```bash
docker compose -p ticketera-sim --env-file simulador.env --profile simulador down -v
```

Los eventos y los usuarios `sim-*` no se borran por API: se resetea el entorno.

## Sin interfaz (corridas reproducibles)

Con `LOCUST_HEADLESS=true`, la corrida usa usuarios, tasa y duración fijos y termina sola:

```bash
LOCUST_HEADLESS=true LOCUST_USERS=100 LOCUST_SPAWN_RATE=10 LOCUST_RUN_TIME=3m SIM_CORRIDA=prueba1 \
  docker compose -p ticketera-sim --env-file simulador.env --profile simulador run --rm simulador
```

- **Variables:** las variables del shell le ganan a las de `simulador.env`. También se pueden fijar en el
  archivo.
- **Resultados:** quedan en `resultados-simulador/`, en la raíz y fuera de git:
  - `prueba1_stats.csv`, `prueba1_stats_history.csv`, `prueba1_failures.csv`, `prueba1_exceptions.csv`;
  - el informe `prueba1.html`.
- **Código de salida:** el comando termina con el de los umbrales.

## Umbrales

Al terminar, la corrida compara el p95 de latencia y la tasa de errores con los umbrales. Escribe en el
log si pasó o qué umbral no cumplió, con el valor medido, y termina con código 0 si los cumple o 1 si
no. Una corrida sin requests no pasa.

## Variables

| Variable | Por defecto | Qué es |
|---|---|---|
| `SIM_IDENTITY_API`, `SIM_CATALOG_API`, `SIM_SALES_API` | sin valor (el compose pone las URLs internas) | URLs de las APIs. Si falta alguna, no arranca y la nombra |
| `SIM_ENTORNO` | — | tiene que ser `simulador` (lo pone `simulador.env`) |
| `SIM_CORRIDA` | se genera (8 caracteres) | id de la corrida: hasta 20 minúsculas, dígitos o guiones |
| `SIM_P95_MS` | 1000 | umbral de p95 en milisegundos |
| `SIM_MAX_ERRORES` | 0.01 | proporción máxima de requests fallidos |
| `SIM_BUSQUEDAS_SIN_RESULTADO` | 0.1 | proporción de búsquedas con un texto sin resultados |
| `SIM_TIMEOUT_S` | 10 | timeout de cada request, en segundos |
| `SIM_PESO_VISITANTE`, `SIM_PESO_CLIENTE` | 9 y 1 | pesos de los usuarios simulados |
| `LOCUST_HEADLESS`, `LOCUST_USERS`, `LOCUST_SPAWN_RATE`, `LOCUST_RUN_TIME` | false, 50, 5, 5m | variables propias de Locust para el modo sin interfaz |
| `SIMULADOR_PORT` | 8089 (18089 en `simulador.env`) | puerto de la interfaz web en `127.0.0.1` |

Un valor inválido (no numérico, negativo o fuera de rango) hace que el simulador no arranque y nombre la
variable.

## Cuidados al leer los resultados

- **Una sola máquina:** el simulador y los servicios comparten la máquina. Las latencias son de punta a
  punta en un entorno de desarrollo, no la capacidad de producción.
- **Eventos recién cargados:** sales copia los eventos publicados de catalog cada
  `CATALOG_SYNC_INTERVALO_SEGUNDOS` (60 s por defecto). Hasta ese ciclo, el detalle de un evento recién
  cargado responde 404 y cuenta como falla. Hay que esperar un minuto después de `cargar-eventos` antes
  de correr. Un 404 sostenido es un hallazgo.
- **Límite de un proceso:** un proceso de Locust satura cerca de unos cientos de usuarios. Para más hacen
  falta workers, que quedan para otro change.

## Desarrollo

```bash
cd services/simulador
uv run --package simulador pytest      # tests unitarios (sin Docker)
```

La lógica de las tareas está en `simulador/escenarios.py`, separada de Locust, y se prueba con un cliente
HTTP falso. `simulador/locustfile.py` solo adapta el cliente de Locust, fija los pesos y evalúa los
umbrales al terminar.
