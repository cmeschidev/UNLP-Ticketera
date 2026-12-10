## Context

Ver `proposal.md` para el porqué. Las piezas que condicionan el diseño son estas:

- **Workspace de uv:** los miembros son `services/*` y `packages/*`. Los paquetes usan el layout `src/`
  con `uv_build` (por ejemplo, `ticketera-dbtools` con su script `ticketera-db`), y cada uno tiene
  `tests/unit` y `tests/integration`.
- **Catalog:** recibe los eventos en `POST /api/v1/owner/events` (rol `event_owner`, cuerpo
  `EventoGestionIn`) y los publica con `POST /api/v1/owner/events/{id}/publish`.
  - **Límites de un sector:** numerado hasta 10.000 asientos, general hasta 100.000 de cupo. Un sector
    numerado exige `asientos_por_fila = 10`, por la restricción transitoria del 2026-12-08.
  - **Límites de texto:** nombre, lugar y dirección hasta 200 caracteres; descripción hasta 1000.
  - **Publicar exige:** tipo, al menos un sector, inicio futuro e `inicio_venta` anterior al inicio.
- **Identity:**
  - **Registro:** `POST /api/v1/auth/register` crea un `customer` (password de 8 a 128 caracteres).
  - **Rol:** `PUT /api/v1/users/{id}/roles/event_owner`, que lo asigna el admin y quita `customer`.
  - **Login:** `POST /api/v1/auth/login` devuelve un access token de 900 s y deja el refresh en una
    cookie. `POST /api/v1/auth/refresh` lee esa cookie.
  - **Límite de login:** 30 por minuto por IP y 5 fallidos por email cada 15 minutos.
  - **Emails:** acepta el dominio `ticketera.local`.

## Goals / Non-Goals

**Goals:**

- Que el formato del dataset y la API de lectura sean los definitivos, para que la fase 2 solo agregue
  etapas de construcción que escriben las mismas instantáneas.
- Que el cargador sea seguro de reintentar y de cortar, y que no exija cambiar ningún servicio.

**Non-Goals:**

- No se hacen etapas con red (sitemap, Wikidata, LLM) ni generación sintética masiva: es la fase 2.
- No hay escenarios de Locust: son del simulador. El cargador es una herramienta de línea de comandos y
  el simulador la reutiliza como librería.
- No se borran los datos cargados: un entorno de prueba se resetea con `docker compose down -v`.

## Decisions

### 1. Paquete con cuatro módulos

Se crea `packages/ticketera-eventos-ar` con el paquete `ticketera_eventos_ar`, dividido en cuatro
módulos:

| Módulo | Qué hace |
|---|---|
| `modelo` | Esquema SQLite y dataclasses de lectura |
| `ensamblado` | Instantáneas → validación → SQLite |
| `lectura` | La API de lectura |
| `carga` | El adaptador, el planificador de fechas y precios, los clientes HTTP, el registro y la CLI |

Las instantáneas y el SQLite van como datos del paquete, en `ticketera_eventos_ar/datos/`, y se ubican
con `importlib.resources`. Hay dos scripts: `ensamblar-eventos` y `cargar-eventos`.

- **Alternativa descartada:** un servicio con API HTTP. Suma contenedor, puertos y base sin que nadie
  necesite consultar el dataset por la red.
- **Alternativa descartada:** scripts sueltos en `scripts/`. Quedan sin tests ni empaquetado y no se
  pueden importar desde el simulador.

### 2. Instantáneas en CSV y JSONL, y SQLite como derivado

Las instantáneas son la fuente de verdad, editable y revisable en un diff:

- `lugares.csv`, `artistas.csv`, `generos.csv` (con la columna del tipo de catalog), `productoras.csv`,
  `personas.jsonl` y `eventos.jsonl` (cada evento con sus artistas, sus sectores y su descripción);
- un `metadatos.json` con la versión, la semilla, la ventana de referencia y la fecha de los precios.

Cada fila real lleva `fuente` y `referencia`.

El SQLite se versiona igual, para que la API de lectura funcione sin ensamblar. Un test garantiza que
coincide con lo que se ensambla.

- **Alternativa descartada:** versionar solo el SQLite. No se puede revisar en un diff ni editar a mano.

### 3. Ensamblado determinista

El ensamblado:

1. crea el SQLite en un archivo temporal;
2. inserta en un orden estable, por clave natural;
3. no guarda marcas de tiempo ni rutas;
4. corre `VACUUM`;
5. reemplaza el archivo de forma atómica.

El esquema fija `PRAGMA page_size`, `journal_mode=DELETE` y `user_version` = versión del esquema. Los
ids son deterministas: slugs para lugares, artistas, géneros y productoras; `e-0001`… por orden del
JSONL para eventos; `p-001`… para personas.

En esta fase la semilla queda en los metadatos y no cambia nada todavía. La fase 2 la usa para generar.

- **Riesgo:** distintas versiones de SQLite podrían escribir distinto. Ver Riesgos.

### 4. Validación antes de escribir

`ensamblado` valida todas las reglas de `platform/event-dataset` y junta todos los errores, cada uno con
el registro y la regla. Si hay alguno, no escribe nada. Las mismas funciones de validación corren en
los tests sobre el SQLite versionado.

### 5. API de lectura en solo lectura

Se abre con `sqlite3.connect("file:<ruta>?mode=ro", uri=True)`, que falla si el archivo no existe y
rechaza las escrituras. Devuelve dataclasses inmutables: `Evento`, `Sector`, `Lugar`, `Artista`,
`Genero`, `Productora`, `Persona` y `Metadatos`. Los filtros de eventos van como argumentos
opcionales.

- **Alternativa descartada:** un ORM (SQLModel). Agrega una dependencia para unas pocas consultas de
  solo lectura.

### 6. El cargador como funciones puras más un orquestador

Las decisiones van en funciones puras y testeables sin red:

- **`planificar`:** elige el subconjunto y los borradores con un `random.Random(semilla)`, proporcional
  por tipo de catalog. Calcula el corrimiento de fechas:
  1. toma el evento más temprano del subconjunto;
  2. busca el menor `k·7` días que lo lleve al rango de 7 a 13 días después del día de la carga;
  3. con estacionalidad, usa el menor `k·364` que deje todo en el futuro.

  Aplica el factor de precios (redondeo al múltiplo de 500 más cercano, mínimo 500) y el tope de
  numerados, que reparte las filas con el método del resto mayor y deja al menos una fila por sector.
- **`adaptar`:** convierte un evento planificado al cuerpo de `EventoGestionIn`. Usa la zona
  `America/Argentina/Buenos_Aires` y arma la dirección como "dirección, ciudad, provincia", recortada
  a 200 caracteres.

El orquestador async hace las llamadas con `httpx.AsyncClient`, un semáforo de `--concurrencia` y un
cliente por owner, que guarda su cookie de refresh.

### 7. Inicios de sesión espaciados

Un limitador de tasa global admite como máximo 25 inicios de sesión por ventana de 60 s, cinco menos
que el límite de identity, por si hay otro cliente en la misma IP. El limitador cubre el login del
admin y el de cada owner.

Los owners se crean en secuencia antes de cargar eventos. Con 10 productoras no hay espera, y con 40
se tarda alrededor de un minuto.

Ante un 429 se espera lo que diga `Retry-After`, o 60 s si no lo dice, y se reintenta. Ante un 401 de
catalog se renueva la sesión del owner con `/refresh` (la cookie va en su cliente) y se reintenta una
vez. Si la renovación falla, se vuelve a iniciar sesión pasando por el limitador.

### 8. Registro de la corrida

El registro es `corridas/<id>.json` en un directorio de estado. Por defecto es
`~/.cache/ticketera-eventos-ar/`, configurable con `--estado`, fuera del repositorio. Guarda:

- las opciones de la corrida;
- los owners: slug → `user_id`, email y contraseña generada;
- los eventos: id del dataset → `{catalog_id, owner, estado, motivo}`.

Se reescribe de forma atómica (archivo temporal y `os.replace`) después de cada cambio de estado, con
un lock asyncio para que las tareas concurrentes no se pisen. Un lock de archivo
(`corridas/<id>.lock`, creado con `O_EXCL`, que guarda el PID y el hostname) impide dos procesos con la misma corrida.
Si el lock quedó de un proceso que ya no existe, se puede liberar con `--forzar`. Si el lock es de otro
host (por ejemplo, de otro contenedor, donde los PID se repiten), no se puede comprobar y también pide
`--forzar`.

La contraseña de cada owner se genera con `secrets` y queda en el registro, que es local y de prueba,
para poder reanudar. No se imprime.

- **Alternativa descartada:** buscar en catalog si el evento ya existe. Catalog no tiene un id externo y
  buscar por nombre es ambiguo.

### 9. Flujo de una carga

```mermaid
sequenceDiagram
    participant C as cargar-eventos
    participant R as Registro (JSON)
    participant I as identity
    participant K as catalog
    C->>R: tomar lock y leer la corrida (o crearla)
    C->>I: POST /auth/login (admin, limitado)
    loop por productora sin owner registrado
        C->>I: POST /auth/register
        C->>I: PUT /users/{id}/roles/event_owner (token admin)
        C->>I: POST /auth/login (owner, limitado)
        C->>R: guardar owner
    end
    par hasta --concurrencia eventos
        C->>K: POST /owner/events (token del owner)
        C->>R: estado creado + catalog_id
        alt no queda en borrador
            C->>K: POST /owner/events/{id}/publish
            C->>R: estado publicado
        else borrador
            C->>R: estado borrador
        end
    end
    C->>R: liberar lock
    C-->>C: resumen y código de salida
```

### 10. Servicios afectados y contratos

- **Microservicios afectados:** ninguno. No cambia ningún contrato.
- **Agregados que se crean a través de las APIs:**
  - en identity, el usuario con el rol `event_owner`, que publica sus eventos de dominio de siempre;
  - en catalog, el evento con sus sectores, que publica lo que publica hoy (la sincronización de sales
    los toma como a cualquier evento).
- **Interacciones, todas sincrónicas por HTTP:**

  | Servicio | Si falla |
  |---|---|
  | identity | el error de login del admin corta la corrida con un mensaje; el error de un owner marca como fallidos los eventos de su productora |
  | catalog | un 5xx, un timeout (10 s) o un error de conexión marcan el evento como fallido y siguen con el resto; un 409 o un 422 también, con el `detail` de catalog como motivo |

  No hay reintentos automáticos de los fallidos dentro de la corrida: se reintentan al reanudar.
- **Roles:** el cargador usa la cuenta admin del entorno para registrar owners y asignar el rol, y la
  cuenta de cada owner (`event_owner`) para crear y publicar. No hay endpoints nuevos ni datos en caché.
- **Concurrencia e idempotencia:** el registro de la corrida evita duplicados al reanudar. Dos procesos
  con la misma corrida se excluyen con el lock. Dentro de un proceso, cada evento lo maneja una sola
  tarea. Un corte justo entre el 201 de catalog y la escritura del registro puede dejar un evento
  creado que el registro no conoce; al reanudar se crea otra vez. Ver Riesgos.

### 11. Docker y compose

No hay contenedores nuevos ni cambios en `docker-compose.yml`. El cargador corre desde el host con
`uv run cargar-eventos` contra un entorno levantado. Por defecto usa `http://localhost:8001` para
identity y `http://localhost:8002` para catalog, y las credenciales del admin demo
(`admin@ticketera.local`), que se pueden cambiar por variables.

Si no hay uv en el host, el README da un comando equivalente con Docker solo: la imagen
`ghcr.io/astral-sh/uv`, que ya usan los Dockerfiles, con el repo montado y la red del host.

Los datos demo de los servicios no cambian. Se recomienda cargar en un proyecto de compose aparte,
como el simulador.

## Risks / Trade-offs

- **[Determinismo según la versión de SQLite]:** otra versión de la librería escribe otros bytes. Pasa
  de verdad: el mismo ensamblado da bytes distintos con SQLite 3.53.1 (Windows) y 3.46.1 (Linux en
  Docker), con el mismo contenido. → El test de reconstrucción compara solo el contenido lógico:
  tablas y filas ordenadas. La igualdad de bytes se prueba entre dos ensamblados en el mismo entorno.
- **[Evento duplicado tras un corte entre el 201 y el registro]** → Es una ventana de milisegundos. El
  registro se escribe apenas llega el 201. En un entorno de prueba un duplicado no rompe nada.
- **[Restricción de 10 asientos por fila]** → El adaptador la toma de una constante. Cuando catalog la
  levante, cambia la constante y la regla de calidad, no el dataset.
- **[Alta lenta de eventos con muchos numerados]** → Catalog crea cada asiento en la transacción del
  alta, y en la prueba real un evento de 18.000 numerados superó el timeout de 10 s. Un timeout así
  además puede dejar el evento creado sin que el registro lo sepa. Se mantiene el timeout y el
  contenido curado tiene como mucho 3.000 numerados por evento, verificado por un test; los estadios
  ponen el resto del público en sectores generales. Para eventos más grandes está `--tope-numerados`.
- **[Catalog no escala con altas concurrentes]** → Medido contra catalog real: un alta tarda 0,35 s en
  serie, 1,1 s para dos en paralelo, 4,2 s para cuatro y 13 s para ocho, con timeouts. Por eso
  `--concurrencia` vale 1 por defecto: es lo más rápido y no supera el timeout de 10 s. Queda anotado
  para revisar en catalog; si mejora, se sube el valor por defecto.
- **[Contraseñas de owners en el registro local]** → Son cuentas de prueba de un entorno descartable. El
  registro vive fuera del repo y no se imprime.
- **[Datos reales de lugares curados a mano]** → Las capacidades y direcciones salen de fuentes
  públicas y quedan citadas en `referencia`. Un error se corrige en el CSV y se reensambla.
- **[Límite de login compartido con otros clientes de la misma IP]** → El tope es de 25 por minuto, y un
  429 se espera y se reintenta.

## Migration Plan

Es un change aditivo, sin migraciones:

1. Agregar el paquete y regenerar `uv.lock`.
2. Verificar en un proyecto de compose aparte: levantar el sistema, cargar 10 eventos, ver los
   publicados en `/events` y reanudar una corrida.

**Rollback:** quitar el paquete y su entrada del lock. Los datos de prueba se descartan con
`docker compose down -v`.

## Open Questions

- Queda para la fase 2 si la semilla debe cambiar algo del contenido curado, por ejemplo el orden. En
  esta fase solo se guarda en los metadatos.
