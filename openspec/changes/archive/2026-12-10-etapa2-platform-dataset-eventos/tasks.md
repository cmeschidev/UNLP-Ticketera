# Tasks

## 1. Paquete y modelo (platform: `ticketera-eventos-ar`, dominio)

- [x] 1.1 Crear `packages/ticketera-eventos-ar`:
  - layout `src/` con `uv_build`;
  - scripts `ensamblar-eventos` y `cargar-eventos`;
  - dependencia `httpx`, marker `integration`, carpetas `tests/unit` y `tests/integration`.

  Verificar que `uv lock` lo suma al workspace, que `uv sync --all-packages` lo instala y que
  `uv run pytest` en el paquete corre (sin tests todavía).
- [x] 1.2 Modelo:
  - el esquema SQLite (tablas, claves, `user_version`, pragmas fijos);
  - las dataclasses inmutables de lectura (`Evento`, `Sector`, `Lugar`, `Artista`, `Genero`,
    `Productora`, `Persona`, `Metadatos`);
  - la constante de 10 asientos por fila y los límites de catalog.

  Tests unitarios: el esquema se crea en memoria y las dataclasses no se pueden modificar.
- [x] 1.3 Reglas de calidad de `platform/event-dataset`, como funciones que devuelven todos los errores,
  cada uno con el registro y la regla:
  - capacidad del lugar;
  - 10 asientos por fila y topes de los sectores;
  - precios múltiplos de 500 y su orden entre sectores;
  - fechas en la ventana y venta anterior al inicio;
  - correspondencia de géneros;
  - límites de texto;
  - referencias;
  - fuente en los registros reales.

  Tests unitarios: un caso válido y un caso inválido por regla.

## 2. Instantáneas y ensamblado (platform: `ticketera-eventos-ar`, infraestructura)

- [x] 2.1 Lectura de las instantáneas (`lugares.csv`, `artistas.csv`, `generos.csv`, `productoras.csv`,
  `personas.jsonl`, `eventos.jsonl`, `metadatos.json`) y ensamblado determinista:
  1. archivo temporal;
  2. orden estable e ids deterministas;
  3. `VACUUM`;
  4. reemplazo atómico.

  Si alguna regla falla, no escribe nada. Tests unitarios con instantáneas chicas de prueba:
  - dos ensamblados dan bytes idénticos;
  - una referencia rota o un sector que excede el lugar hacen fallar el ensamblado con el registro y la
    regla, sin crear el archivo;
  - el ensamblado no abre conexiones de red (socket bloqueado en el test).
- [x] 2.2 Comando `ensamblar-eventos`: escribe en el SQLite del paquete o en `--salida <ruta>` y
  devuelve un código distinto de 0 si hay errores. Test unitario del CLI con instantáneas de prueba.

## 3. Contenido curado (platform: `ticketera-eventos-ar`, datos)

- [x] 3.1 Taxonomía completa en `generos.csv`, con su tipo de catalog. Incluye rock, pop, cuarteto,
  cumbia, trap/urbano, tango (recital y baile), folclore, jazz, electrónica, clásica/ópera, teatro,
  stand-up, infantil, musicales, danza y circo. Test: todo género tiene un tipo válido.
- [x] 3.2 Lugares y artistas reales:
  - al menos 15 lugares, con 5 o más fuera del AMBA, con dirección, ciudad, provincia, coordenadas,
    capacidad, tipo de sala, `fuente` y `referencia` (Wikidata u otra fuente pública);
  - al menos 25 artistas con sus géneros y su referencia.
- [x] 3.3 Productoras y personas:
  - al menos 8 productoras ficticias con perfil (géneros, regiones, tipos de sala);
  - al menos 30 personas ficticias con ciudad, géneros con pesos, rango de precio, frecuencia y tamaño
    de grupo, y emails en un dominio reservado para pruebas.
- [x] 3.4 Al menos 30 eventos en `eventos.jsonl`:
  - fechas y horarios por tipo dentro de la ventana de referencia;
  - sectores según el tipo de sala y precios en ARS, con como mucho 3.000 numerados por evento;
  - descripciones escritas a mano sin hechos sobre personas reales;
  - al menos uno por tipo de catalog, uno con varios artistas, uno solo con numerados y uno solo con
    generales.

  Ensamblar el SQLite y versionarlo. Tests sobre el SQLite versionado:
  - cumple todas las reglas;
  - cumple la cobertura mínima de la fase 1 (cantidades, tipos, provincias);
  - tiene el mismo contenido lógico (tablas y filas) que el que se ensambla de las instantáneas
    versionadas; los bytes pueden variar entre versiones de SQLite.

## 4. API de lectura (platform: `ticketera-eventos-ar`, aplicación)

- [x] 4.1 API de lectura sobre `file:...?mode=ro`:
  - eventos con artistas y sectores, filtrables por tipo, género, provincia, ciudad y productora;
  - lugares, artistas, géneros, productoras, personas, correspondencia y metadatos;
  - abre el SQLite versionado por defecto, o una ruta dada.

  Tests unitarios sobre el SQLite versionado:
  - los filtros;
  - un archivo inexistente da un error con la ruta y no crea el archivo;
  - un intento de escritura se rechaza y el archivo no cambia;
  - dos lectores concurrentes en procesos distintos leen lo mismo.

## 5. Cargador (platform: `ticketera-eventos-ar`, aplicación e infraestructura)

- [x] 5.1 Planificación pura:
  - subconjunto reproducible y proporcional por tipo;
  - borradores por semilla;
  - corrimiento de fechas en múltiplos de 7 (el primer evento entre 7 y 13 días después) y de 364 con
    estacionalidad;
  - `inicio_venta` en el pasado → el momento de la carga;
  - factor de precios con redondeo a 500 y mínimo de 500;
  - tope de numerados con reparto por resto mayor, 10 por fila y al menos una fila por sector.

  Tests unitarios con fechas fijas, que cubren los escenarios de la spec (sábado 21:00, enero con
  estacionalidad, 12.000 × 1,3 = 15.500, tope 400 → 300/100).
- [x] 5.2 Adaptador al cuerpo de `EventoGestionIn`: nombre, descripción, lugar, dirección con ciudad y
  provincia recortada a 200, fecha y hora, `inicio_venta` con zona `America/Argentina/Buenos_Aires`,
  tipo por correspondencia y sectores con `asientos_por_fila` solo en los numerados. Tests unitarios:
  - todo evento del SQLite versionado produce un cuerpo que valida contra un modelo Pydantic espejo de
    `EventoGestionIn`, con sus límites y validadores;
  - cuarteto → `concierto`.
- [x] 5.3 Registro de la corrida y lock:
  - JSON atómico (temporal y `os.replace`) en `--estado`, por defecto `~/.cache/ticketera-eventos-ar/`;
  - lock con `O_EXCL` y PID, con `--forzar` para liberar un lock huérfano.

  Tests unitarios:
  - un corte simulado deja el registro consistente;
  - un segundo proceso con la misma corrida falla enseguida;
  - con `--forzar` se libera un lock de un PID inexistente.
- [x] 5.4 Clientes de identity y catalog y orquestador:
  - limitador de 25 inicios de sesión por 60 s;
  - creación secuencial de owners (registro, rol, login), con una contraseña de `secrets`;
  - semáforo de concurrencia, 1 por defecto (catalog rinde más en serie);
  - crear y luego publicar o dejar en borrador;
  - renovar con `/refresh` y reintentar una vez ante un 401;
  - esperar `Retry-After` ante un 429;
  - timeout de 10 s;
  - errores por evento sin cortar la carga;
  - reanudación según el registro.

  Tests unitarios contra fakes HTTP de identity y catalog (transporte simulado de `httpx`):
  - un owner por productora con el email `productora-<slug>+<corrida>@ticketera.local`;
  - cada evento con el token de su owner;
  - el porcentaje de borradores;
  - como mucho 25 logins por ventana, con 40 productoras y reloj simulado;
  - un token vencido se renueva sin duplicar el evento;
  - un 500 en un evento deja los demás cargados;
  - catalog caído marca todo como fallido con código distinto de 0;
  - un 409 al registrar un owner marca los eventos de su productora;
  - credenciales de admin inválidas cortan sin crear nada;
  - reanudar `c1` carga solo lo que falta y publica lo que quedó creado;
  - `c2` crea owners nuevos.
- [x] 5.5 CLI `cargar-eventos`: opciones y variables de entorno, validación de opciones antes de llamar a
  los servicios, resumen (publicados, borradores, fallidos, salteados, owners, duración, ruta del
  registro) y código de salida. Tests unitarios:
  - opciones inválidas fallan sin llamadas;
  - el resumen y el código de salida para una carga completa y para una con fallas.
- [x] 5.6 Test de integración (marker `integration`) contra identity y catalog reales con Docker:
  - cargar 10 eventos con 20 % de borradores;
  - verificar con `GET /api/v1/events` que aparecen los 8 publicados con su tipo, lugar y sectores, y no
    los borradores;
  - verificar en identity los owners con `event_owner`;
  - reanudar la misma corrida y comprobar que no crea nada.

  Se reutiliza el armado de entorno de los tests de integración del workspace si existe. Si no, se
  levanta con el compose raíz en un proyecto aparte.

## 6. Documentación y verificación

- [x] 6.1 README del paquete:
  - qué es el dataset, qué es real y qué es sintético, y las fuentes;
  - cómo editar las instantáneas y reensamblar;
  - cómo usar la API de lectura;
  - cómo cargar con uv y con Docker solo (imagen de uv con el repo montado y la red del host);
  - las opciones del cargador y dónde queda el registro.

  Sumar el paquete al árbol del README raíz y un paso en "Cómo levantar y verificar". Verificar que
  los comandos del README funcionan copiados tal cual.
- [x] 6.2 Suite del paquete en verde (`uv run pytest` en `packages/ticketera-eventos-ar`, incluida la
  integración), `ruff check` y `ruff format --check` desde la raíz, `uv lock --check` y
  `openspec validate etapa2-platform-dataset-eventos --strict`.
- [x] 6.3 Desde un clon limpio y solo con Docker:
  1. `docker compose up --build --wait` levanta todo el sistema, sin cambios respecto de antes;
  2. con el comando Docker del README, cargar 10 eventos en una corrida nueva;
  3. verlos en `http://localhost:3002/events`;
  4. cortar una carga más grande a mitad de camino y reanudarla con la misma corrida, sin duplicados;
  5. confirmar que `ensamblar-eventos` reproduce el SQLite versionado.

## Workflow follow-up

- Mergear primero el PR #145, con la spec del dataset en `service/platform`, para que el PR de este
  change muestre solo lo suyo.
- Archivar el change con su entrada en `docs/bitacora.md` y abrir el PR a `service/platform`.
- Actualizar `.scratch/dataset-eventos-ar/spec.md`: la fase 1 hecha y la fase 2 pendiente (fuentes
  reales, generación de unos 5.000 eventos y descripciones con el LLM).
