# Spec: dataset de eventos de Argentina

Status: done

Etapa II, pieza de plataforma. Nombre del change previsto: `etapa2-platform-dataset-eventos`. Surge de
una entrevista con `/grill-me` del 2026-12-09. Es previo e independiente del simulador
(`.scratch/simulador-stress/`, que pasa a la Etapa II) y del futuro servicio de recomendaciones.

## Problem Statement

Para probar tiketeAR con carga real y para construir las recomendaciones de la Etapa II hacen falta
miles de eventos creíbles: artistas y lugares que existen, fechas que caen en días razonables,
sectores y precios acordes a cada sala, y descripciones con texto suficiente para que un LLM entienda
de qué se trata cada evento. Hoy catalog tiene nueve eventos demo cargados por su semilla. Cargar
eventos a mano no escala, y los datos al azar ("Evento 1234" en "Lugar 56") no ejercitan nada real: ni
la variedad de cupos para el stress test ni la señal de gustos que necesitan las recomendaciones.

No hay una fuente comercial accesible. Ticketmaster no opera en Argentina y su Discovery API no la
cubre. Las ticketeras locales (Passline, Ticketek, All Access, Plateanet) no publican APIs. Las páginas
de Ticketek se arman en el navegador y no traen fechas ni precios en el HTML. Lo único abierto es el
sitemap de Ticketek, con unas 21.800 URLs con la forma `/<artista>/<lugar>`, y las fuentes abiertas
(Wikidata y los datos abiertos de la Ciudad).

## Solution

Un dataset versionado de unos 5.000 eventos argentinos, guardado como archivo SQLite dentro de un
paquete del workspace. Ningún servicio lo usa en producción: es un dataset fuente.

- **Datos reales y datos sintéticos.** Los artistas y los lugares son reales: los pares artista–lugar
  salen del sitemap de Ticketek, y sus atributos (géneros, ciudad, capacidad, coordenadas) de Wikidata y
  BA Data. Las fechas, los precios, los sectores, las productoras y los clientes son sintéticos. Las
  descripciones las escribe un LLM una sola vez, sin inventar hechos sobre personas reales.
- **Carga por la API.** Un comando lee el dataset y crea los eventos en catalog por su API pública, con
  un `event_owner` por productora, como lo haría la gente real. Corre las fechas para que los eventos
  sean futuros y registra cada corrida para poder reanudarla.
- **Personas.** El dataset trae unas 300 personas sintéticas con gustos definidos. El simulador las usa
  para comprar de forma coherente, y las recomendaciones las usan para verificar sus resultados.
- **Reconstrucción.** El dataset se reconstruye a partir de instantáneas versionadas, sin red ni LLM, y
  da el mismo archivo byte a byte.

## User Stories

1. Como integrante del equipo, quiero un dataset de unos 5.000 eventos argentinos versionado en el repo, para tener siempre los mismos datos de prueba sin depender de servicios externos.
2. Como integrante del equipo, quiero que los artistas y los lugares sean reales, para que los datos se vean creíbles en la landing y para que un LLM pueda usar lo que ya sabe de ellos.
3. Como integrante del equipo, quiero que las fechas, los precios, los sectores y las productoras sean sintéticos, para no presentar como reales eventos que no existen.
4. Como integrante del equipo, quiero que cada lugar tenga ciudad, provincia, dirección, coordenadas, capacidad y tipo de sala, para generar sectores acordes y para que las recomendaciones puedan usar la ubicación.
5. Como integrante del equipo, quiero que cada artista tenga sus géneros y su origen, para que las recomendaciones tengan señal de gustos.
6. Como integrante del equipo, quiero que un evento pueda tener varios artistas (festivales, ciclos), para representar la oferta real.
7. Como integrante del equipo, quiero una taxonomía de dos niveles (categoría y género), para distinguir cuarteto de tango o stand-up de teatro infantil.
8. Como integrante del equipo, quiero una tabla de correspondencia explícita entre los géneros del dataset y los 6 tipos de catalog, para cargar los eventos hoy y cambiar solo la tabla si catalog amplía su lista.
9. Como integrante del equipo, quiero que los sectores salgan de plantillas por tipo de sala, escaladas a la capacidad real del lugar, para que un estadio tenga campo y plateas y un teatro tenga platea y pullman.
10. Como integrante del equipo, quiero que cada evento use una fracción de la capacidad del lugar, para no tener todos los recitales con el estadio lleno.
11. Como integrante del equipo, quiero precios en ARS con una fecha de referencia, por rangos según género, nivel del lugar y sector, redondeados a múltiplos de 500 o 1000, para que se vean como precios reales.
12. Como integrante del equipo, quiero aplicar un factor de ajuste a los precios al cargar, para compensar la inflación sin regenerar el dataset.
13. Como integrante del equipo, quiero que los sectores numerados respeten la regla vigente de 10 asientos por fila, para que catalog y sales los acepten.
14. Como integrante del equipo, quiero limitar al cargar los asientos numerados por evento, para que un estadio no genere 40.000 butacas cuando no hace falta.
15. Como integrante del equipo, quiero que las fechas del dataset estén en una ventana de referencia y que el cargador las corra en múltiplos de 7 días, para que los eventos sean futuros y conserven el día de la semana.
16. Como integrante del equipo, quiero elegir si se mantiene la estacionalidad al correr las fechas, para que la costa siga en verano y los festivales del interior en su mes.
17. Como integrante del equipo, quiero que los eventos se repartan como la oferta real (alrededor de 45 % en el AMBA y el resto en Córdoba, Rosario, Mendoza, Mar del Plata y festivales del interior), para que las recomendaciones por ubicación tengan sentido.
18. Como integrante del equipo, quiero unas 40 productoras ficticias con perfil propio (rock en estadios, teatro independiente, folclore en el interior, electrónica), para que cada evento tenga un organizador y la carga se reparta entre owners.
19. Como integrante del equipo, quiero que las productoras sean ficticias, para no mostrar empresas reales vendiendo en la plataforma.
20. Como integrante del equipo, quiero títulos armados por patrón ("Divididos en el Teatro Gran Rex", "Festival …"), para que sean consistentes y no dependan de un LLM.
21. Como integrante del equipo, quiero descripciones escritas por un LLM una sola vez y guardadas en el dataset, para tener texto rico sin pagar el LLM en cada carga o test.
22. Como integrante del equipo, quiero que las descripciones no inventen hechos sobre personas reales (discos, premios, giras, invitados, despedidas), para no publicar información falsa sobre artistas reales.
23. Como integrante del equipo, quiero que cada descripción guarde el modelo y la versión del prompt que la generaron, para saber cuáles regenerar si cambia el prompt.
24. Como integrante del equipo, quiero que cada dato guarde su fuente (sitemap de Ticketek, Wikidata con su QID, BA Data, estimado o sintético), para saber qué es real y qué no.
25. Como integrante del equipo, quiero unas 300 personas sintéticas con ciudad, géneros preferidos con pesos, rango de precio, frecuencia de compra y si van solas o en grupo, para que el simulador compre de forma coherente.
26. Como integrante del equipo, quiero usar esas personas como verdad de referencia, para evaluar si las recomendaciones le ofrecen a cada una lo que le gusta.
27. Como integrante del equipo, quiero que las personas tengan nombres y emails ficticios, para no usar datos de gente real.
28. Como integrante del equipo, quiero un comando que cargue en catalog un subconjunto del dataset (`--eventos 200`) o el dataset completo, para elegir el volumen según la prueba.
29. Como integrante del equipo, quiero que el cargador cree un `event_owner` por productora en identity y cargue cada evento con el token de su owner, para que los eventos tengan dueños reales en el sistema.
30. Como integrante del equipo, quiero que el cargador publique los eventos y deje un porcentaje configurable en borrador, para tener eventos a la venta y también en gestión.
31. Como integrante del equipo, quiero que cada carga use un id de corrida que aparezca en los emails de los owners, para separar los datos de corridas distintas.
32. Como integrante del equipo, quiero que el cargador guarde un registro de la corrida que relacione cada evento del dataset con su id en catalog y su owner, para reanudar una carga cortada sin duplicar.
33. Como integrante del equipo, quiero que el simulador pueda leer ese registro, para que las compras de cada persona vayan a eventos de catalog que corresponden al dataset.
34. Como integrante del equipo, quiero cargar en paralelo con un límite configurable, para que la carga sea rápida sin saturar los servicios.
35. Como integrante del equipo, quiero que el cargador respete el límite de 30 inicios de sesión por minuto de identity y renueve los tokens que vencen, para no tener que tocar identity.
36. Como integrante del equipo, quiero un resumen al terminar la carga (cargados, fallidos, salteados y duración), para saber si la carga salió bien.
37. Como integrante del equipo, quiero que un error en un evento se registre y no corte la carga de los demás, para no perder una carga larga por un caso puntual.
38. Como integrante del equipo, quiero reconstruir el SQLite desde las instantáneas sin red ni LLM, para ajustar el generador sin volver a leer las fuentes ni pagar el LLM.
39. Como integrante del equipo, quiero que la reconstrucción con la misma semilla dé el mismo archivo byte a byte, para que el SQLite versionado se pueda verificar.
40. Como integrante del equipo, quiero volver a leer una sola fuente con `--refrescar <etapa>`, para actualizar el sitemap o Wikidata sin rehacer todo.
41. Como integrante del equipo, quiero que los lugares se resuelvan de forma automática en Wikidata y que los dudosos se revisen a mano una vez, quedando marcados en la instantánea, para evitar errores como un Gran Rex en Rosario.
42. Como integrante del equipo, quiero que la capacidad que falte se estime según el tipo de sala y quede marcada como estimada, para no descartar lugares útiles.
43. Como integrante del equipo, quiero que los lugares que no se pueden resolver se descarten junto con sus pares, para no cargar datos dudosos.
44. Como integrante del equipo, quiero que los géneros de los artistas salgan de Wikidata con la misma revisión manual, para que las recomendaciones no partan de géneros equivocados.
45. Como desarrollador de las recomendaciones, quiero una API Python de lectura del dataset (eventos, lugares, artistas, géneros, personas), para usarlo como corpus sin escribir SQL.
46. Como desarrollador del simulador, quiero la misma API de lectura, para generar compras según las personas sin duplicar el acceso al dataset.
47. Como integrante del equipo, quiero que las dependencias del constructor (cliente de Anthropic, lectura de fuentes) sean opcionales, para que no entren en las imágenes de los servicios.
48. Como integrante del equipo, quiero que la clave de Anthropic se lea de una variable de entorno y nunca se guarde en el repo, para no exponerla.

## Implementation Decisions

- **Paquete nuevo del workspace:** `ticketera-eventos-ar`, en `packages/`, con cuatro partes:
  - el SQLite versionado;
  - el constructor por etapas;
  - el comando de carga `cargar-eventos`;
  - una API Python de lectura.
  Las dependencias del constructor van en un grupo opcional, y las de la carga son solo las de un
  cliente HTTP.
- **Modelo propio y normalizado del SQLite:**

  | Tabla | Contenido |
  |---|---|
  | `lugar` | nombre, dirección, ciudad, provincia, coordenadas, capacidad, `capacidad_estimada`, tipo de sala y QID de Wikidata |
  | `artista` | nombre, origen y QID |
  | `genero` | categoría y género, por ejemplo `musica/cuarteto` o `escenicas/stand-up` |
  | `artista_genero` | relación entre artistas y géneros |
  | `productora` | nombre, slug y perfil |
  | `evento` | título, descripción, fecha y hora en la ventana de referencia, `inicio_venta`, lugar, productora y género principal |
  | `evento_artista` | artistas de cada evento, con su orden |
  | `sector` | nombre, numerado o no, forma (filas × asientos por fila, o cupo) y precio en ARS |
  | `persona` | ciudad, géneros con pesos, rango de precio, frecuencia de compra y tamaño de grupo |
  | `fuente` | procedencia de cada registro |
  | `correspondencia_tipo` | género del dataset → tipo de catalog |
  | `metadatos` | versión del dataset, semilla, ventana de referencia, fecha de los precios, modelo y versión del prompt |

  Los asientos no se guardan expandidos: los genera catalog a partir de la forma del sector.
- **Adaptador al contrato actual de catalog** (`EventoGestionIn`):
  - Arma `nombre` con el título, `descripcion` (máximo 1000 caracteres), `lugar` y `direccion`.
  - Elige `tipo` con la tabla de correspondencia hacia los seis valores: concierto, jazz, teatro,
    electrónica, folk y danza.
  - Convierte cada sector a `capacidad`, `precio` y `asientos_por_fila`. Hoy son 10 asientos por fila en
    los numerados, por la restricción transitoria del 2026-12-08.
  - No envía imágenes: la API de gestión las rechaza y la landing usa la imagen de marca.
  - Cuando catalog sume participantes u organizador, se agregan en el adaptador sin regenerar el dataset.
- **Taxonomía:** dos niveles (categoría y género) que cubren la oferta argentina: rock, pop, cuarteto,
  cumbia, trap y urbano, tango, folclore, jazz, electrónica, clásica y ópera, teatro, stand-up, infantil,
  musicales, danza y circo. Ejemplos de correspondencia:
  - cuarteto, cumbia, trap y ópera → concierto;
  - tango → concierto si es recital, danza si es espectáculo de baile;
  - stand-up, infantil y musicales → teatro.
- **Constructor por etapas.** Cada etapa escribe una instantánea versionada en archivos CSV o JSONL
  chicos:
  1. **Pares:** una sola lectura del sitemap de Ticketek, que su `robots.txt` publica, sin abrir páginas.
     Guarda artista, lugar, URL de origen y fecha de lectura.
  2. **Lugares:** busca candidatos en Wikidata (nombre, en Argentina, tipo de recinto) y BA Data, y deja
     una columna `revisado`.
     - Los dudosos se revisan a mano y quedan marcados.
     - Si falta la capacidad, se estima por tipo de sala y queda marcada.
     - Los lugares que no se pueden resolver se descartan, junto con sus pares.
  3. **Artistas:** busca sus géneros en Wikidata, con la misma revisión manual.
  4. **Generación sintética:** con semilla fija, arma productoras, eventos, sectores, precios y personas.
  5. **Descripciones:** las escribe un modelo chico (Haiku) y se indexan por un hash de los datos del
     evento, el modelo y la versión del prompt.
     - El prompt recibe artista, géneros, lugar, ciudad, tipo y productora.
     - Prohíbe hechos sobre personas reales: discos, premios, giras, invitados y despedidas.
     - Solo describe el estilo, la experiencia y el lugar.
  6. **Ensamblado del SQLite:** determinista, con orden estable y sin marcas de tiempo variables, para
     que el archivo sea idéntico byte a byte.

  Reconstruir desde las instantáneas no usa red ni LLM. Con `--refrescar <etapa>` se vuelve a leer una
  fuente. La clave de Anthropic se lee de una variable de entorno que no va al repo.
- **Generación sintética:**
  - **Eventos:** unos 5.000 en unos 400 lugares, con unos 1.500 artistas, en una ventana de referencia de
    12 meses.
  - **Reparto geográfico:** alrededor de 45 % en el AMBA y el resto en Córdoba, Rosario, Mendoza, Mar del
    Plata (sobre todo en verano) y festivales del interior.
  - **Fechas:** días y horarios según el tipo de evento (recitales viernes y sábado a la noche, matinés
    infantiles el fin de semana a la tarde, festivales en su temporada).
  - **Sectores:** salen de plantillas por tipo de sala, escaladas a una fracción de la capacidad del
    lugar.
    - Estadio y club: campo no numerado (60–70 %) y plateas numeradas.
    - Teatro y auditorio: platea, pullman y palcos, todo numerado.
    - Boliche o club chico: general no numerada y VIP.
    - Aire libre o festival: general y preferencial, no numeradas.
  - **Precios:** en ARS a una fecha de referencia, por rangos según género, nivel del lugar y sector
    (VIP > platea > campo), redondeados a 500 o 1000.
  - **Productoras:** unas 40 ficticias, cada una con un perfil que condiciona sus géneros, regiones y
    tipos de sala.
  - **Personas:** unas 300 ficticias, con gustos coherentes con la oferta de su ciudad.
- **Fechas al cargar:** el cargador corre todas las fechas e `inicio_venta` la misma cantidad de días,
  siempre múltiplo de 7, para que el primer evento caiga unos días después de la carga.
  - La opción de estacionalidad elige el corrimiento para que cada evento quede en el mismo mes del año.
  - Si no se pide, cada evento conserva solo el día de la semana.
- **Cargador (`cargar-eventos`):**
  - **Opciones:** URLs de identity y catalog, credenciales del admin, `--corrida`, `--eventos N` o
    `--todos`, `--borradores <porcentaje>`, `--concurrencia`, `--factor-precios`,
    `--tope-numerados`, `--estacionalidad` y `--semilla`. El subconjunto se elige de forma
    reproducible y proporcional por región y género.
  - **Owners:** el cargador inicia sesión como admin. Por cada productora:
    1. registra la cuenta con `POST /api/v1/auth/register`, con el email
       `productora-<slug>+<corrida>@…`;
    2. le asigna `event_owner` con `PUT /api/v1/users/{id}/roles/event_owner`;
    3. inicia sesión con esa cuenta.
  - **Límites de identity:** espacia los inicios de sesión por debajo de 30 por minuto y renueva los
    tokens con `/refresh`.
  - **Eventos:** crea cada evento con el token de su owner y lo publica, salvo el porcentaje que queda en
    borrador. Un error en un evento queda registrado y la carga sigue.
  - **Registro de la corrida:** un JSON fuera del repo que guarda, para cada id del dataset, su id en
    catalog, su owner y su estado. Si se corre de nuevo con el mismo id, saltea lo ya cargado; con un id
    nuevo, carga todo de nuevo con otros owners.
  - **Resumen final:** cargados, en borrador, fallidos, salteados y duración.
- **API de lectura:** funciones o clases de solo lectura sobre el SQLite: eventos con sus filtros
  básicos, lugares, artistas, géneros, productoras, personas, la correspondencia de tipos y los
  metadatos. Abre el archivo en modo solo lectura. La usan el cargador, el simulador y las
  recomendaciones.
- **Relación con el simulador:** el simulador pasa a la Etapa II en dos fases:
  1. catálogo y navegación, con este cargador más escenarios de lectura y de alta de usuarios;
  2. compras según las personas, con competencia por butacas.
  El dataset no depende del simulador.

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento observable: el contenido del dataset que devuelve
  la API de lectura, los pedidos que hace el cargador y el registro que deja, no cómo se arma cada
  etapa por dentro.
- **Seam 1: el dataset a través de la API de lectura** (sin red ni Docker). Primero se verifica la
  reconstrucción:
  - reconstruir desde las instantáneas con la semilla fija da un SQLite idéntico al versionado;
  - con otra semilla da otro.

  Después, los invariantes sobre el SQLite versionado:
  - las cantidades están dentro de lo esperado;
  - todo evento tiene lugar, productora, género, al menos un artista y al menos un sector;
  - los sectores no superan la capacidad del lugar;
  - los numerados tienen 10 asientos por fila;
  - las fechas están dentro de la ventana de referencia y respetan los días y horarios por tipo;
  - todo género tiene correspondencia con un tipo válido de catalog;
  - los precios son positivos, redondeados y crecen de campo a VIP;
  - las descripciones no están vacías, tienen como máximo 1000 caracteres y guardan su modelo y su
    versión de prompt;
  - todo registro real tiene fuente;
  - el reparto geográfico está cerca del objetivo.
- **Seam 2: el cargador contra fakes HTTP de identity y catalog** (sin Docker). Verifica que:
  - crea un owner por productora con el id de corrida en el email;
  - asigna el rol y carga cada evento con el token de su owner;
  - publica todo menos el porcentaje de borradores;
  - el adaptador produce cuerpos válidos para `EventoGestionIn`;
  - las fechas se corren en múltiplos de 7 y conservan el día de la semana, y el mes con
    estacionalidad;
  - el factor de precios y el tope de numerados se aplican;
  - espacia los inicios de sesión bajo el límite y renueva un token vencido;
  - un error en un evento no corta la carga;
  - el registro de la corrida permite reanudar sin duplicar;
  - el resumen cuenta bien.
- **Seam 3: carga real contra el sistema con Docker,** en un proyecto de compose aparte. Se carga un
  subconjunto chico y se verifica por `GET /api/v1/events` que los eventos publicados aparecen con su
  tipo, lugar y sectores, y que los borradores no aparecen. Es la verificación manual del change.
- **Etapas con red del constructor:** se prueban con respuestas grabadas (sitemap, Wikidata y LLM)
  contra la instantánea que producen, sin llamar a las fuentes reales en los tests.
- **Prior art:**
  - los fakes HTTP y los tokens de prueba de `ticketera-auth.testing`, usados en los tests de payments
    y notifications;
  - el test de notifications que compara un literal de la migración con las constantes del dominio,
    para comparar artefactos versionados;
  - la verificación con Docker desde una copia limpia de cada change.

## Out of Scope

- El servicio de recomendaciones con LLM: tendrá su propia spec.
- Los escenarios de Locust y las compras según las personas: pertenecen al simulador
  (`.scratch/simulador-stress/`).
- Las imágenes de los eventos. Si se quieren imágenes por género, va en un change aparte de catalog
  para que su API las acepte. Las fotos de artistas reales se descartan por derechos de imagen.
- Ampliar el `tipo` de catalog o sumarle participantes y organizador (búsqueda de la Etapa III).
- Escribir directo en las bases de los servicios o saltear sus APIs.
- Mantener el dataset al día con la cartelera real: es un dataset de prueba, no una agenda.
- Leer páginas de ticketeras o usar datos comerciales más allá de los nombres del sitemap.
- Guardar compras o historiales en el dataset: los genera el simulador por la API de sales.

## Further Notes

- **Minuta de la reunión de Etapa II** ([`docs/reuniones/2026-12-09-etapa2.md`](../../docs/reuniones/2026-12-09-etapa2.md)).
  Esta spec cubre el punto 3, "Integración con fuentes externas":
  - investigar APIs reales de eventos;
  - evaluar Wikipedia para los artistas (acá se usa Wikidata, que tiene los mismos datos de forma
    estructurada);
  - adaptar los datos al modelo de tiketeAR;
  - usar los eventos para probar las recomendaciones.

  También deja preparado lo que la minuta plantea para las recomendaciones:
  - la similitud por etiquetas, categorías y artistas sale de los géneros y los artistas;
  - las recomendaciones por localidad, de la ciudad y la provincia de cada lugar;
  - los populares para usuarios nuevos, de las compras que genera el simulador.

  En el punto 5, el cargador es la base de las pruebas comparativas con y sin caché. La minuta asigna a
  José la investigación de APIs de eventos: el resultado de abajo es un punto de partida para revisar
  con él antes de proponer el change.
- **Fuentes revisadas el 2026-12-09:**
  - [Ticketmaster Discovery API](https://developer.ticketmaster.com/products-and-docs/apis/discovery-api/v2):
    no cubre Argentina.
  - [International Discovery API](https://developer.ticketmaster.com/products-and-docs/apis/international-discovery/v2):
    sin Argentina y sin claves nuevas.
  - **Sitemap de Ticketek:** unas 21.800 URLs, con URLs viejas mezcladas.
  - **Alternativa Teatral:** sitemap abierto, sobre todo con foros y notas.
  - **Eventbrite AR:** sitemaps de categorías, sin búsqueda pública en su API.
  - **Passline y tuentrada:** sin datos útiles.
  - [BA Data](https://buenosaires.gob.ar/innovacionytransformaciondigital/datos-abiertos-de-buenos-aires):
    API CKAN sin clave, con el grupo "cultura y turismo".
- La clave de Anthropic solo se necesita para generar descripciones nuevas. Con las instantáneas
  versionadas, nadie más la necesita.
- **Orden sugerido:**
  1. Modelo, API de lectura y ensamblado desde instantáneas armadas a mano para unos pocos eventos.
  2. Etapas de fuentes (sitemap, Wikidata) y revisión de lugares y artistas.
  3. Generación sintética completa y descripciones.
  4. Cargador.
- Se relaciona con `.scratch/simulador-stress/spec.md`, que usa el cargador, la API de lectura y las
  personas, y con la futura spec de recomendaciones.

## Comments

- **2026-12-10:** fase 1 hecha con el change `etapa2-platform-dataset-eventos`. Incluye el modelo, la
  API de lectura, el ensamblado desde 31 eventos curados a mano y el cargador `cargar-eventos`.
  Queda la fase 2: fuentes reales (sitemaps, Wikidata), generación de unos 5.000 eventos y
  descripciones con el LLM. Cambios respecto de esta spec:
  - el contenido tiene como mucho 3.000 numerados por evento;
  - `--concurrencia` vale 1 por defecto;
  - el SQLite versionado se compara por contenido, no por bytes.

  El motivo de cada cambio está en el design archivado.
- **2026-12-11:** aunque por decisiones académicas no habrá Etapa III, la fase 2 (fuentes reales,
  generación de unos 5.000 eventos y descripciones con el LLM) sigue dentro de los pendientes de
  Etapa II, junto con las recomendaciones, la caché y las pruebas de rendimiento asociadas al
  dataset y al simulador. La decisión sobre la Etapa III no los cancela; su priorización queda en
  manos de la Etapa II. Lo único que queda fuera de la entrega final es lo exclusivamente previsto
  para la Etapa III, que podrá incorporarse en una evolución futura del sistema orientada a un
  entorno productivo o a necesidades reales de negocio.
- **2026-12-12:** fase 2 hecha con el change `etapa2-platform-dataset-fuentes` (incrementos A/B/C
  y generador): fuentes reales (sitemap de Ticketek, Wikidata y SINCA), dataset ampliado 1.500
  eventos en `datos/generado/` (parametrizable a 5.000), descripciones por plantillas en vez de
  LLM, y validación integral + carga controlada verificadas. Queda pendiente la carga de los
  1.500 en un entorno real y la operación de la caché/recomendaciones que consumen el dataset.
- **2026-12-13:** vuelve a haber Etapa III, con las entradas de cortesía
  (`.scratch/entradas-de-cortesia/`). No cambia nada de este dataset ni de los pendientes de la Etapa II
  que lo usan.
- **2026-12-14:** el adaptador de carga entrega `ciudad` y `provincia` a Catalog (#256, #257)
  y la suite del dataset pasó en el SHA de [validación integral](../../docs/validacion-recommendations-etapa2.md).
  Esto no cambia el estado de otros trabajos del dataset ni acredita una carga masiva en producción.
- **2026-12-15:** cierre de la Etapa II. Las dos fases están hechas. El dataset de 1.500 eventos se cargó
  completo en un entorno local aislado: 1.425 publicados, 75 borradores y 0 fallidos en 668,5 s.
