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

## Etapa de pares del sitemap de Ticketek (fase 2, incremento 1)

La construcción del dataset completo va por etapas, y cada etapa persiste su propia instantánea
en `src/ticketera_eventos_ar/datos/etapas/` para poder refrescarla sin releer las demás fuentes.
La primera etapa extrae los pares artista–lugar del sitemap público de Ticketek (índice
`sitemap.xml` y sus hijos, sin abrir páginas del sitio):

```bash
uv run extraer-pares   # --url, --salida y --fecha son opcionales
```

El resultado es `datos/etapas/pares.csv`, ordenado por `(artista, lugar)`, con columnas
`artista,lugar,url_origen,sitemap,fuente,fecha_consulta`: cada fila conserva la URL exacta de
donde salió. La escritura es atómica (si la descarga falla, la instantánea anterior queda intacta)
y el resumen cuadra: URLs leídas = pares + descartes. Se descartan con motivo las secciones del
sitio (`musica/jazz`), las URLs que no tienen dos segmentos (páginas sueltas de artista o lugar),
los slugs inválidos y los pares duplicados. Los tests de la etapa no usan red: corren contra XML
grabado y un transporte simulado.

**Consulta real del 2026-12-11** (primera corrida, contra el sitemap vivo): 21.775 URLs en 2
sitemaps, **12.783 pares únicos** — 8.621 artistas y 858 lugares (slugs) distintos — con 369
descartes por sección y 8.623 por no tener dos segmentos (0 por slug inválido y 0 duplicados).
Ejemplos: `divididos/teatro-gran-rex`, `la-beriso` con 36 lugares y `niceto-club` como el lugar
con más pares (1.135). Los slugs que no son lugares reales (p. ej. `online`) quedan en la
instantánea: los descarta la etapa de resolución (ver abajo).

### Resolución contra Wikidata (lugares y artistas)

Cada lugar y artista único de `pares.csv` se resuelve contra Wikidata buscando el nombre del
slug (español y, si no hay hits, inglés). Se acepta solo si el match es **inequívoco**: en lugares,
un único candidato que supera el filtro de Argentina (P17/coordenadas); en artistas, un único
resultado que no es una obra (álbum/canción) con un género P136 mapeable a la taxonomía. Todo lo
demás queda en la instantánea con su estado (`ambiguo`, `descartado`, `sin_genero`,
`no_encontrado`) y el motivo.

```bash
uv run resolver-lugares --limite 50    # mitad frecuentes, mitad cola con semilla
uv run resolver-artistas --limite 100
```

Las consultas van espaciadas (1 s por defecto, `--intervalo`), con reintentos acotados ante
429/5xx respetando `Retry-After`, y el estado por candidato se guarda tras cada uno en
`lugares-estado.json` / `artistas-estado.json` (fuera de git): relanzar el comando reanuda sin
reconsultar lo ya procesado. Las instantáneas resultantes (`datos/etapas/lugares.csv` y
`artistas.csv`) incluyen la frecuencia en el sitemap, el QID y la referencia. La capacidad sin
P1083 se estima por tipo de sala y queda marcada (`capacidad_estimada`); los géneros crudos de
Wikidata se conservan aunque no mapeen (`generos_wikidata`). Sin restricción de nacionalidad: el
origen del artista es un dato, no un filtro.

**Prueba real controlada del 2026-12-11** (sin leer Ticketek de nuevo; 50 lugares y 100 artistas,
mitad frecuentes y mitad de cola, intervalo de 1 s):

| Etapa | Resueltos | Ambiguos | Descartados | No encontrados | Consultas | Tiempo |
|---|---|---|---|---|---|---|
| Lugares (50) | 6 (12 %; frecuentes 3/25, cola 3/25) | 2 (`teatro-coliseo`, `teatro-opera`) | 10 | 32 | 125 | 126 s (2,5 s/candidato) |
| Artistas (100) | 22 (22 %; frecuentes 19/50, cola 3/50) | 3 | 38 `sin_genero` | 37 | 335 | 338 s (3,4 s/candidato) |

En lugares resueltos, la capacidad real cubre 2 de 6 (el resto estimada) y hay 5 teatros y 1
auditorio en CABA, Santa Fe y Neuquén; ejemplos: Teatro Gran Rex (Q7691917, capacidad real 3262)
y Teatro El Círculo de Rosario. El hallazgo principal: los recintos más frecuentes del sitemap
(`niceto-club`, `quality-espacio`, `boris-club`) ni siquiera tienen entidad en Wikidata, así que
su descarte es «no encontrado», no ambiguo. En artistas, los géneros mapeados entre los 22
resueltos son rock (16), pop (3), cumbia (2) y ópera (2); ejemplos: Divididos (Q3244088, «rock
alternativo»), La Beriso (Q5962202, «hard rock») y La Delio Valdez (Q111687569, «cumbia»). La
prueba corrigió dos falsos positivos antes de medir: los álbumes con género ya no generan
ambigüedad (`guasones`) y el género «drama» de cine/TV ya no mapea a teatro. Conclusión: Wikidata
sola resuelve una minoría; el volumen de la fase 2 necesita sumar las demás fuentes en el
incremento de generación. La resolución masiva no se ejecutó.

### Fuentes nacionales del SINCA (lugares y fiestas)

La fuente principal de lugares y festivales nacionales es el portal del Ministerio de Cultura
(`datos.cultura.gob.ar`, CKAN, CC-BY-4.0 — atribución: Sistema de Información Cultural de la
Argentina, SINCA): salas de teatro, centros culturales, casas del Bicentenario y fiestas y
festivales, todos con coordenadas y cobertura en las 24 provincias. YVERA/SINTA no se usa: su
portal responde 403 de Cloudflare incluso en la API, sin acceso programático verificable.

```bash
uv run extraer-fuentes                       # descarga los 4 recursos y normaliza
uv run extraer-fuentes --recurso fiestas     # refresca solo ese recurso
uv run extraer-fuentes --sin-descargar       # regenera desde los crudos ya presentes
```

Los crudos se preservan byte a byte en `datos/etapas/fuentes/crudo/` con un `metadatos.json`
(URL de descarga, fecha de consulta, fecha de modificación del recurso, licencia y sha256). De
ahí salen dos instantáneas normalizadas: `lugares-fuentes.csv` (2.561 filas: 1.364 salas, 1.065
centros y 132 casas tras deduplicar) y `fiestas.csv` (3.243: 2.500 fiestas/festivales, 461
aniversarios y 282 carnavales). La normalización decodifica UTF-8/latin-1, resuelve la provincia
por el código de dos dígitos de la fuente (verificado contra el texto y las coordenadas: en el
SINCA, 14=Córdoba, 18=Corrientes, 22=Chaco y 26=Chubut), valida coordenadas y conserva la
capacidad tal cual viene —vacía si falta (solo 1.056 de 2.561 lugares traen capacidad—; no se
estima nada en esta etapa. `asistentes_aprox` de las fiestas (numérico en 1.162 filas) es un dato
histórico y jamás se interpreta como capacidad. Descartes de la descarga real: 2 fiestas por
coordenadas inválidas y 13 duplicados en total (mismo nombre, provincia y coordenadas).

**Incremento B (cruce SINCA → Wikidata), misma prueba controlada de 50 lugares:** con el SINCA
primero, los resueltos suben de 6/50 a **11/50** (9 por el SINCA — Quality Espacio, Teatro El
Círculo, Ciudad Cultural Konex, Gran Rex por variante de nombre, Auditorio de Belgrano, Velma
Café, Lola Membrives, El Vitral y Plaza de la Música — y 2 que siguen resolviendo solo por
Wikidata), las consultas externas bajan de 125 a **94** (−25 %) y el tiempo de 126 s a 101 s. De
los 11 resueltos, 10 traen capacidad: 8 del SINCA y 1 real de Wikidata (Estadio Ruca Che), 1
estimada (Centro Cultural de la Ciencia, vía Wikidata) y 1 vacía (Plaza de la Música: el SINCA
no la trae y Wikidata no la resolvió; no se estimó). Los ambiguos pasan a 3 (`teatro-coliseo`,
`teatro-opera` y ahora `teatro-nini-marshall`, con salas homónimas en dos provincias que
Wikidata no desempató). El cruce de duplicados entre recursos nacionales ya viene aplicado en
`lugares-fuentes.csv` (3 duplicados exactos removidos); quedan 50 grupos de nombres homónimos en
la misma provincia (p. ej. seis «Teatro Español» bonaerenses en localidades distintas) y 134
puntos de coordenadas compartidas entre filas de distinto nombre, que se preservan como registros
separados con su procedencia porque pueden ser salas distintas en un mismo complejo. La resolución
masiva no se ejecutó.

### Semillas de fiestas para la generación (incremento C)

Las fiestas del SINCA se convierten en semillas de la futura generación con
`uv run extraer-semillas` (sin descargas: lee `fiestas.csv`). Cada fila conserva categoría y
temáticas originales, y suma un género temático de la taxonomía según su naturaleza —el carnaval
es `fiesta/carnaval`, no cuarteto; lo comunitario/gastronómico/productivo nunca se fuerza a un
género musical—, el mes habitual como número (`mes_fuente=sinca`, o `generado-semilla` con la
distribución observada en las 915 sin mes, donde febrero también es el más frecuente: 250),
`artistas_requeridos` (`no` en 2.358 celebraciones comunitarias/cívicas/productivas;
`opcional` en el resto) y `campos_por_generar` (fecha, hora, lugar, descripción, sectores,
precios, inicio de venta, productora: todo sintético futuro). Los asistentes aproximados quedan
como `asistentes_aprox_historico` y jamás como capacidad; ningún lugar se presume al aire libre.
Las **3.243 fiestas son utilizables** en las 24 jurisdicciones (géneros: aniversario 572,
general 545, patronal 435, artistica 404, tradicional 396, carnaval 319, folklore 201,
productiva 167, gastronomica 157, originarios 47).

**Ajustes previos a la generación (sin tocar el esquema SQLite):** la calidad ahora admite
eventos con cero artistas y lugares sintéticos con referencia a la semilla y capacidad marcada
como estimada; la taxonomía suma nueve géneros `fiesta/*` y `cultura/*` cuyas correspondencias
con los seis tipos de Catalog son una aproximación documentada —ningún tipo describe ferias o
celebraciones comunitarias, así que van al más cercano (folk como tradición popular, teatro para
lo artístico) y la precisión queda en el género del dataset y la temática original—; y la
capacidad sintética futura tiene política acotada en `construccion/fiestas.capacidad_sintetica()`
(asistentes históricos × 0,25 de simultaneidad, entre 200 y 20.000, o default por tipo de sala,
siempre con su regla de procedencia). La generación todavía no se implementó.

### Generador del dataset ampliado

`uv run generar-eventos --cantidad 1500` (100–5.000, `--semilla`, `--tope-numerados 1500` por
defecto) combina las semillas de fiestas con los pares de Ticketek ya resueltos (artista de la
resolución dirigida de los 200 más frecuentes + lugar inequívoco SINCA/Wikidata/curado) y
escribe una salida independiente en `datos/generado/` —instantáneas, `eventos-ar.sqlite` y
`reporte-generacion.json` con la trazabilidad evento por evento—, sin pisar la fase 1. El
muestreo es estratificado por provincia (pesos de raíz cuadrada) y por fuente (70/30 flexible:
si un pool no alcanza, el faltante pasa al otro y queda asentado), y si la cantidad supera los
pools genera ediciones con otra fecha, nunca filas repetidas. Las fiestas reutilizan el lugar
SINCA de su localidad siempre como **asociación sintética** (la fiesta no nombra el recinto) o
crean uno sintético con capacidad estimada acotada; los pares usan solo vínculos ya resueltos.
Primera corrida real: 1.469 nuevos + 31 curados = **1.500 eventos** (1.295 de fiestas y 174 de
pares —el pool completo elegible: déficit de cuota de pares informado en el reporte, sin forzar
datos—), 3.004 sectores y 755.130 asientos numerados, en las 24 provincias. Doble corrida con
la misma semilla: `eventos.jsonl` byte-idéntico. La carga de este dataset con
`cargar-eventos --dataset datos/generado/eventos-ar.sqlite` es el paso siguiente (sección 4
del change), no ejecutado todavía.

### Validación integral y carga controlada del dataset ampliado

Los 1.500 eventos generados validan contra el contrato de entrada de Catalog (adaptador +
espejo de `EventoGestionIn`: 0 errores, tipos dentro de los seis vigentes) y la generación es
determinista en todo el dataset: dos corridas con la misma semilla producen instantáneas y
SQLite byte-idénticos. La muestra de carga de 200 (el generador con `--cantidad 200`: 118
fiestas, 51 pares y 31 curados; 24 provincias; 135 eventos con sectores numerados) se cargó
con el cargador existente en un proyecto de compose aislado (puertos 18xxx, volúmenes propios,
sales activo, payments excluido) sin tocar el entorno principal:

| Métrica | Resultado |
|---|---|
| Carga total | 200 publicados, 0 fallidos en **108,3 s** (64 s de alta de 39 owners por el limitador de logins de identity + 44 s de eventos) |
| Alta en Catalog (`POST /owner/events`) | mediana 59 ms, p95 198 ms |
| Publicación (`POST .../publish`, incluye el aviso a sales) | mediana 118 ms (tramos: 148 → 90 → 123 → 92 ms, **sin degradación**) |
| Aviso a sales (`PUT .../inventory`) | mediana 94 ms (125 → 65 ms entre tramos), 0 no notificados, 0 5xx |
| Correspondencia Catalog↔Sales | 200/200: sectores, capacidades y conteo de asientos idénticos (404 sectores, 157.470 asientos); disponibilidad mediana 16 ms |
| Idempotencia | Re-corrida con la misma `--corrida`: 200 salteados, 0 owners nuevos, listado invariante (209 con la semilla demo) |
| Recursos (reposo tras la carga) | catalog 250 MiB, sales 277 MiB, db 164 MiB |

**Extrapolación:** a 1.500 eventos el grueso sigue siendo serial (~220 ms/evento medidos →
~6–7 min + 1 min de owners); a 5.000 el costo por evento crece porque cada `PUT` de sales
re-escanea el listado público paginado (hoy 2–3 páginas; a 5.000 serían ~50), estimándose
2–3,5 h en serie. Alternativas sin tocar microservicios: cargar con sales detenido y dejar que
el ciclo periódico de 60 s reconcilie todo de una vez, o cargar por tandas. El entorno aislado
se dio de baja con `down -v` al terminar; la carga de los 1.500 no se ejecutó.

**Carga integral de los 1.500** (mismo procedimiento aislado, dataset completo): 1.500
publicados y 0 fallidos en **566 s** —64 s de alta de owners (limitador de logins) y 502 s de
eventos—. Por tramos de 200 se confirma la degradación localizada en la sincronización:
el alta en Catalog es **plana** (mediana 12–27 ms en los 8 tramos, sin tendencia), pero el
`PUT` de inventory de sales crece monótono (mediana 63 → 90 → 134 → 171 → 236 → 227 → 306 →
286 ms) y con él el publish (92 → 331 ms), porque cada aviso re-escanea el listado público
completo paginado (de 2 a 15 páginas). Cero 5xx, cero avisos no notificados, cero 429 de
identity (el limitador del cargador espacia bien). Correspondencia completa verificada:
1.500/1.500 eventos, 3.004 sectores y 755.130 asientos idénticos entre Catalog y Sales, e
idempotencia por re-corrida (1.500 salteados, listado invariante en 1.509 con la semilla demo).
Recursos en reposo tras la carga: catalog 185 MiB, sales 222 MiB, db 437 MiB, con el directorio
de datos del motor en 1,2 GB (incluye WAL y las demás bases del proyecto). Extrapolación
refinada a 5.000 con el modelo lineal del PUT (≈ +0,2 ms por evento listado): ~50–70 min en
serie, dominados por ese escaneo; cargar con sales detenido (reconcilia el ciclo periódico de
una vez) lo reduce al costo del alta plano (~150 s + owners). Frente a la prueba de 200
(108 s, sin degradación visible porque el escaneo era de 2–3 páginas), la extrapolación
original de 2–3,5 h para 5.000 resultó pesimista: el modelo lineal medido es el que manda.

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
