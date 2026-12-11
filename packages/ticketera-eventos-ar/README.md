# ticketera-eventos-ar

Dataset de espectáculos de Argentina y su cargador. Sirve para dos cosas:

- sembrar un entorno de tiketeAR con eventos verosímiles para pruebas de carga y demos;
- ser el corpus del futuro servicio de recomendaciones con LLM, con personas ficticias que tienen
  preferencias.

El dataset es un SQLite versionado (`src/ticketera_eventos_ar/datos/eventos-ar.sqlite`) que se arma, sin
red, a partir de instantáneas de texto. Esta es la fase 1: unos 30 eventos curados a mano. La fase 2
suma fuentes reales automatizadas y unos 5.000 eventos (ver `.scratch/dataset-eventos-ar/spec.md`).

## Qué es real y qué es sintético

| Registro | Fuente | Detalle |
|---|---|---|
| Lugares | real | Nombre, dirección, coordenadas y capacidad de [Wikidata](https://www.wikidata.org), citada en `referencia`. Si Wikidata no tiene capacidad, se estima y se marca `capacidad_estimada = 1`. |
| Artistas | real | Nombre, origen y géneros, con su entidad de Wikidata en `referencia`. |
| Géneros | curado | Dos niveles (`musica/cuarteto`) y su tipo de evento de catalog. |
| Productoras | sintético | Nombres y perfiles inventados. |
| Eventos | sintético | Combinan lugares y artistas reales en fechas de 2027. Las descripciones son genéricas y no afirman hechos sobre personas reales. |
| Personas | sintético | Nombres inventados con emails en el dominio reservado `ejemplo.test`. |

Las reglas de calidad (`calidad.py`) se verifican al ensamblar: ids únicos, referencias, coordenadas
dentro de la Argentina, capacidad de los sectores contra la del lugar, numerados de 10 asientos por fila
y hasta 10.000, precios múltiplos de 500 que crecen con la clase del sector, fechas dentro de la ventana
y venta anterior al evento, textos dentro de los límites de catalog y emails de prueba.

## Editar las instantáneas y reensamblar

Las instantáneas están en `src/ticketera_eventos_ar/datos/instantaneas/`:

| Archivo | Contenido |
|---|---|
| `metadatos.json` | versión, semilla, ventana de fechas y fecha de referencia de los precios |
| `generos.csv` | `id,categoria,nombre,tipo_catalog`, con `id = categoria/nombre` |
| `lugares.csv` | dirección, ciudad, provincia, coordenadas, capacidad, tipo de sala y referencia |
| `artistas.csv` | origen, géneros separados por `;` y referencia |
| `productoras.csv` | nombre y perfil |
| `personas.jsonl` | una persona por línea; el id (`p-001`…) sale del orden |
| `eventos.jsonl` | un evento por línea; el id (`e-0001`…) sale del orden |

Un evento tiene esta forma (en una sola línea en el archivo):

```json
{"titulo": "Divididos en el Gran Rex", "descripcion": "Una noche de rock en la calle Corrientes.",
 "fecha": "2027-03-13", "hora": "21:00", "inicio_venta": "2027-02-01T10:00",
 "lugar": "teatro-gran-rex", "productora": "sur-produce", "genero": "musica/rock",
 "artistas": ["divididos"],
 "sectores": [{"nombre": "Platea", "clase": "platea", "numerado": true, "filas": 120, "precio": 65000},
              {"nombre": "Pullman", "clase": "general", "numerado": false, "cupo": 1500, "precio": 45000}]}
```

`inicio_venta` es hora de Buenos Aires. Las clases de sector son `general`, `preferencial`, `platea` y
`vip`. Los numerados llevan `filas` (10 asientos por fila); los generales, `cupo`.

Después de editar, desde `packages/ticketera-eventos-ar`:

```bash
uv run ensamblar-eventos        # valida y reescribe el SQLite versionado
uv run pytest -m "not integration"
```

Si una regla falla, el comando lista los errores, termina con código 1 y no toca el SQLite. Con las
mismas instantáneas el contenido es siempre el mismo, y en un mismo entorno también los bytes (otra
versión de SQLite, por ejemplo en Linux, puede escribir otros bytes con el mismo contenido). Un test
comprueba que el versionado tiene el contenido que se ensambla: hay que commitear las instantáneas y el
SQLite juntos.

## API de lectura

```python
from ticketera_eventos_ar.lectura import abrir

with abrir() as lector:  # o abrir("otra/ruta.sqlite")
    folk = lector.eventos(tipo="folk")  # filtros: tipo, genero, provincia, ciudad, productora
    cordoba = lector.eventos(provincia="Córdoba")
    for e in folk:
        print(e.titulo, e.lugar.ciudad, [a.nombre for a in e.artistas], [s.precio for s in e.sectores])
    lector.lugares()
    lector.artistas()
    lector.generos()
    lector.productoras()
    lector.personas()
    lector.correspondencia()  # {"musica/cuarteto": "concierto", ...}
    lector.metadatos()
```

Abre el archivo en solo lectura (`mode=ro`): no lo crea si no existe, rechaza las escrituras y admite
varios procesos a la vez. Devuelve las dataclasses inmutables de `modelo.py`.

## Cargar eventos en un entorno

`cargar-eventos` carga eventos por las APIs públicas de identity y catalog, como lo haría la gente:

1. inicia sesión como admin;
2. por cada productora crea una cuenta `productora-<slug>+<corrida>@ticketera.local`, le asigna
   `event_owner` e inicia sesión con ella;
3. crea cada evento con el token de su productora y lo publica, salvo los que deja en borrador.

Antes de enviarlos corre todas las fechas la misma cantidad de semanas, para que el primer evento caiga
entre 7 y 13 días después de la carga y cada uno conserve su día de la semana y su hora.

No escribe en las bases de los servicios ni borra lo que cargó: un entorno de prueba se resetea con
`docker compose down -v`. Conviene cargar en un proyecto de compose aparte, como el simulador.

### Con el contenedor `db-init` (recomendado)

La imagen de `db-init`, la de las herramientas de plataforma, incluye el comando, y en el compose ya
tiene las URLs internas de identity y catalog y las credenciales del admin. Con el sistema levantado
(`docker compose up --build --wait`), desde la raíz del repo:

```bash
docker compose run --rm db-init cargar-eventos --todos
```

No es un servicio nuevo ni corre al arrancar: `db-init` sigue aprovisionando las bases en cada
`docker compose up`, y la carga se pide aparte cuando se la quiere. Los registros de las corridas
quedan en el volumen `eventos-ar-estado`, así que repetir el comando con la misma `--corrida` reanuda,
y `docker compose down -v` los borra junto con los datos.

### Con uv

Con el sistema levantado (`docker compose up --build --wait`), desde `packages/ticketera-eventos-ar`:

```bash
uv run cargar-eventos --eventos 10
```

### Solo con Docker

Contra un entorno que no levanta este compose, sin uv en el host, con la misma imagen de uv que usan
los Dockerfiles. Desde la raíz del repo, en bash:

```bash
docker run --rm -v "$PWD":/repo -w /repo/packages/ticketera-eventos-ar \
  -e UV_PROJECT_ENVIRONMENT=/venv -v ticketera-eventos-ar-estado:/root/.cache/ticketera-eventos-ar \
  --add-host=host.docker.internal:host-gateway \
  ghcr.io/astral-sh/uv:0.13.5-python3.12-trixie-slim \
  uv run --frozen cargar-eventos --eventos 10 \
  --identity-url http://host.docker.internal:8001 --catalog-url http://host.docker.internal:8002
```

`UV_PROJECT_ENVIRONMENT` deja el entorno virtual dentro del contenedor, sin tocar el `.venv` del repo.
En Git Bash de Windows, anteponer `MSYS_NO_PATHCONV=1` (para que no reescriba `/repo` y `/venv`) y
usar `"$(pwd -W)"` en lugar de `"$PWD"`, que puede ser una ruta de MSYS que Docker no encuentra.
El volumen `ticketera-eventos-ar-estado` conserva los registros para poder reanudar.

### Opciones

| Opción | Por defecto | Qué hace |
|---|---|---|
| `--eventos N` / `--todos` | (una de las dos) | cuántos eventos cargar; el subconjunto es proporcional por tipo |
| `--semilla S` | la del dataset | hace reproducibles el subconjunto y los borradores |
| `--borradores P` | 5 | porcentaje de eventos que quedan en borrador (0 a 100) |
| `--estacionalidad` | no | corre las fechas en años de 364 días: cada evento conserva su mes |
| `--factor-precios F` | 1 | multiplica los precios y redondea a múltiplos de 500 (mínimo 500) |
| `--tope-numerados N` | sin tope | máximo de asientos numerados por evento; reduce filas proporcionalmente |
| `--concurrencia N` | 1 | eventos en paralelo; catalog rinde más en serie (ver abajo) |
| `--corrida ID` | generado | id de la corrida (minúsculas, números y guiones); repetirlo reanuda |
| `--estado DIR` | `~/.cache/ticketera-eventos-ar` | dónde guardar los registros |
| `--forzar` | no | libera el lock de una corrida cuyo proceso ya no existe |
| `--dataset RUTA` | el SQLite versionado | otro dataset |
| `--identity-url` | `http://localhost:8001` | también `TICKETERA_IDENTITY_URL` |
| `--catalog-url` | `http://localhost:8002` | también `TICKETERA_CATALOG_URL` |
| `--admin-email` | `admin@ticketera.local` | también `TICKETERA_ADMIN_EMAIL` |
| `--admin-password` | `admin1234` | también `TICKETERA_ADMIN_PASSWORD` |

Las opciones inválidas fallan antes de llamar a los servicios, con código 2.

### Registro, reanudación y resumen

Cada corrida guarda `corridas/<id>.json` en el directorio de estado, con las opciones, los owners (con su
contraseña generada, para poder reanudar) y el estado de cada evento: `creado`, `publicado`, `borrador` o
`fallido` con el motivo. Se reescribe de forma atómica después de cada paso, así que un corte no pierde lo
hecho. Un archivo `corridas/<id>.lock` impide que dos procesos usen la misma corrida.

Repetir el comando con la misma `--corrida` reutiliza los owners, saltea lo publicado o en borrador,
publica lo que quedó creado y reintenta lo fallido. Un id nuevo crea owners nuevos y carga todo otra vez.

Al terminar muestra publicados, borradores, fallidos (con su motivo), salteados, owners creados,
duración y la ruta del registro. Códigos de salida:

| Código | Significado |
|---|---|
| 0 | ningún evento falló |
| 1 | falló al menos un evento (el registro permite reanudar) |
| 2 | opciones inválidas |
| 3 | no se pudo empezar: corrida en uso, o login del admin rechazado o sin conexión |

La concurrencia es 1 por defecto porque catalog crea cada asiento en la transacción del alta y, medido,
rinde más en serie: unos 0,35 s por evento, contra 13 s por evento con 8 en paralelo.

El cargador respeta los límites de identity: como mucho 25 inicios de sesión por minuto, espera
`Retry-After` ante un 429 y renueva la sesión de un owner si catalog responde 401.

## Tests

```bash
cd packages/ticketera-eventos-ar
uv run pytest -m "not integration"   # unitarios: reglas, ensamblado, lectura, plan, adaptador, cargador
uv run pytest -m integration         # carga real contra identity y catalog con Docker
```

La integración levanta `identity` y `catalog` del compose raíz en el proyecto `ticketera-semilla-test`,
con puertos propios (18001 y 18002), y lo baja con `down -v`. Para usar un entorno ya levantado, definir
`TICKETERA_IDENTITY_URL` y `TICKETERA_CATALOG_URL`.
