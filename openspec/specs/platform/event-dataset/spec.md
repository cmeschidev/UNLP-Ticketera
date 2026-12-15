# platform/event-dataset Specification

## Purpose

Define el dataset de eventos de Argentina: un archivo SQLite versionado que sirve como semilla de las
pruebas de carga y como corpus del sistema de recomendación. Cubre su contenido, cómo se reconstruye
de forma reproducible, las reglas de calidad que cumplen sus datos y la API de lectura que usan los
demás componentes.

## Requirements

### Requirement: Lugares y artistas

El dataset SHALL contener lugares y artistas.

- **Lugar:** nombre, dirección, ciudad, provincia, coordenadas, capacidad, una marca de capacidad estimada
  y tipo de sala (estadio, club, teatro, auditorio, boliche o aire libre).
- **Artista:** nombre, origen y uno o más géneros.

#### Scenario: Lugar con ubicación y capacidad

- **WHEN** se lee cualquier lugar del dataset
- **THEN** tiene ciudad, provincia, coordenadas, capacidad mayor que cero y uno de los tipos de sala

### Requirement: Taxonomía de géneros

El dataset SHALL clasificar los géneros en dos niveles, categoría y género. Cada género SHALL tener
correspondencia con uno de los tipos de evento de catalog: `concierto`, `jazz`, `teatro`,
`electronica`, `folk` o `danza`.

#### Scenario: Género con categoría y tipo

- **WHEN** se lee el género `musica/cuarteto`
- **THEN** su categoría es `musica` y corresponde al tipo `concierto`

### Requirement: Eventos y sectores

Cada evento del dataset SHALL tener título, descripción, fecha y hora, inicio de venta, lugar,
productora, género principal, cero o más artistas en orden y uno o más sectores. Los eventos de
espectáculo con intérpretes los listan; las celebraciones sin artistas asociados (p. ej. fiestas
comunitarias del SINCA) SHALL ser válidas con la lista vacía. Cada sector SHALL tener nombre, si
es numerado, forma y precio en ARS. El dataset MUST NOT guardar los asientos expandidos.

#### Scenario: Evento completo

- **GIVEN** el dataset versionado
- **WHEN** se lee cualquier evento
- **THEN** tiene título, descripción, fecha, hora, inicio de venta, lugar, productora, género principal
  y al menos un sector (con o sin artistas asociados)

#### Scenario: Sectores como forma

- **GIVEN** un evento con un sector numerado de 20 filas de 10 asientos
- **WHEN** se lee el sector
- **THEN** informa 20 filas, 10 asientos por fila y capacidad 200, sin una fila por asiento

### Requirement: Productoras y personas

El dataset SHALL contener productoras y personas.

- **Productora:** nombre, slug único y perfil.
- **Persona:** nombre, ciudad, géneros preferidos con pesos, rango de precio, frecuencia de compra y
  tamaño de grupo habitual.

El dataset MUST NOT guardar compras de las personas.

#### Scenario: Persona con gustos

- **WHEN** se lee cualquier persona
- **THEN** tiene al menos un género preferido con peso mayor que cero y un rango de precio válido

### Requirement: Fuente y metadatos

Cada registro SHALL indicar su fuente: si es real o sintético y, si corresponde, su referencia. El
dataset SHALL guardar sus metadatos: versión, semilla, ventana de referencia de fechas y fecha de
referencia de los precios.

#### Scenario: Metadatos presentes

- **WHEN** se leen los metadatos
- **THEN** informan la versión, la semilla, la ventana de referencia y la fecha de los precios

### Requirement: Datos reales y datos sintéticos

Los lugares y los artistas SHALL ser reales. Las productoras, las personas, las fechas, los precios y
los sectores SHALL ser sintéticos. Las productoras y las personas MUST tener nombres ficticios, y los
emails de las personas MUST usar un dominio reservado para pruebas.

Las descripciones MUST NOT afirmar hechos sobre personas reales: discos, premios, giras, invitados o
despedidas. Pueden describir el estilo, la experiencia y el lugar.

Cada registro real MUST indicar su fuente.

#### Scenario: Lugar real con fuente

- **GIVEN** el lugar "Teatro Gran Rex" en el dataset
- **WHEN** se consulta su fuente
- **THEN** figura como real, con su referencia

#### Scenario: Productora ficticia

- **WHEN** se consulta la fuente de cualquier productora
- **THEN** figura como sintética

### Requirement: Sectores válidos

En cada evento, la suma de las capacidades de los sectores SHALL NOT superar la capacidad del lugar. Un
sector numerado del dataset SHALL tener 10 asientos por fila y hasta 10.000 asientos. Un sector no
numerado SHALL tener hasta 100.000 de cupo.

#### Scenario: Dataset versionado válido

- **GIVEN** el SQLite versionado en el repositorio
- **WHEN** se verifican todas las reglas de calidad
- **THEN** ninguna falla

#### Scenario: Instantánea con un sector que excede el lugar

- **GIVEN** una instantánea con un evento cuyos sectores suman más que la capacidad de su lugar
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla, nombra el evento y la regla incumplida, y no escribe el SQLite

### Requirement: Precios válidos

Los precios SHALL ser positivos y múltiplos de 500. Dentro de un evento, un sector VIP o de platea
SHALL NOT costar menos que uno de campo o general.

#### Scenario: VIP más barato que el campo

- **GIVEN** una instantánea con un evento cuyo VIP cuesta menos que su campo
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla y nombra el evento y la regla de precios

### Requirement: Fechas válidas

Todas las fechas SHALL caer dentro de la ventana de referencia, y el inicio de venta de cada evento
SHALL ser anterior a su inicio.

#### Scenario: Venta posterior al evento

- **GIVEN** una instantánea con un evento cuya venta empieza después que el evento
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla y nombra el evento y la regla de fechas

### Requirement: Textos y referencias válidos

Título, lugar y dirección SHALL tener como máximo 200 caracteres, y la descripción como máximo 1000,
como en catalog. Cada género SHALL tener correspondencia con un tipo de catalog. Todo evento SHALL
referenciar un lugar, una productora, un género y artistas existentes.

#### Scenario: Descripción demasiado larga

- **GIVEN** una instantánea con una descripción de 1200 caracteres
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla y nombra el evento y el límite

### Requirement: Ensamblado reproducible

El dataset SHALL ensamblarse a partir de instantáneas versionadas en texto (CSV o JSONL) con un
comando que no usa red. Con las mismas instantáneas y la misma semilla, el ensamblado MUST producir el
mismo contenido (tablas y filas), y en un mismo entorno un archivo idéntico byte a byte. El SQLite
versionado MUST tener el mismo contenido que el que produce el ensamblado de las instantáneas
versionadas. Los bytes pueden variar entre versiones de la librería SQLite.

#### Scenario: Reconstrucción idéntica

- **GIVEN** las instantáneas y la semilla versionadas
- **WHEN** se ensambla el dataset en un directorio temporal
- **THEN** el archivo resultante tiene las mismas tablas y filas que el SQLite versionado

#### Scenario: Ensamblado sin red

- **GIVEN** un entorno sin acceso a la red
- **WHEN** se ensambla el dataset
- **THEN** termina bien y produce el mismo archivo

#### Scenario: Ensamblados repetidos

- **WHEN** se ensambla el dataset dos veces seguidas con las mismas entradas
- **THEN** los dos archivos son idénticos

#### Scenario: Instantánea con una referencia rota

- **GIVEN** una instantánea con un evento cuyo lugar no existe en la instantánea de lugares
- **WHEN** se ensambla el dataset
- **THEN** el ensamblado falla, nombra el evento y la referencia faltante, y no escribe el SQLite

### Requirement: Contenido curado de la fase 1

El dataset de esta fase SHALL contener eventos curados a mano con estas cantidades mínimas:

- al menos 30 eventos;
- al menos 15 lugares, con al menos 5 fuera del AMBA;
- al menos 25 artistas;
- al menos 8 productoras;
- al menos 30 personas.

Entre los eventos MUST haber al menos uno por cada tipo de catalog, al menos uno con varios artistas,
al menos uno solo con sectores numerados y al menos uno solo con sectores no numerados.

#### Scenario: Cobertura de tipos

- **WHEN** se agrupan los eventos por el tipo de catalog de su género
- **THEN** los 6 tipos tienen al menos un evento

#### Scenario: Cobertura geográfica

- **WHEN** se agrupan los lugares por provincia
- **THEN** al menos 5 lugares están fuera de la Ciudad de Buenos Aires y del Gran Buenos Aires

### Requirement: API de lectura del dataset

El paquete SHALL ofrecer una API de lectura que abra el SQLite en modo solo lectura. Por defecto abre
el archivo versionado; también puede recibir otra ruta. Devuelve:

- eventos, con sus artistas y sectores, filtrables por tipo de catalog, género, provincia, ciudad y
  productora;
- lugares, artistas, géneros, productoras y personas;
- la correspondencia de tipos y los metadatos.

La API MUST NOT modificar el archivo. Varios procesos MUST poder leerlo al mismo tiempo.

#### Scenario: Filtrar por tipo

- **WHEN** se piden los eventos de tipo `folk`
- **THEN** se devuelven solo los eventos cuyo género corresponde a `folk`, cada uno con sus artistas y
  sectores

#### Scenario: Lecturas simultáneas

- **WHEN** dos procesos leen el dataset al mismo tiempo
- **THEN** los dos obtienen los mismos datos y el archivo no cambia

#### Scenario: Archivo inexistente

- **WHEN** se abre la API con una ruta que no existe
- **THEN** falla con un error que nombra la ruta, sin crear un archivo vacío

#### Scenario: Intento de escritura

- **WHEN** alguien intenta escribir a través de la conexión que abre la API
- **THEN** la escritura se rechaza y el archivo queda igual

### Requirement: Pares artista–lugar desde el sitemap de Ticketek

Una etapa de construcción SHALL leer el sitemap público de Ticketek (índice e hijos, sin abrir
páginas) y extraer los pares `<artista>/<lugar>` de las URLs de dos segmentos. Cada descarte
SHALL tener un motivo (sección, profundidad, slug inválido, duplicado) y el total de URLs SHALL
ser la suma de pares y descartes.

#### Scenario: Par artista–lugar válido

- **WHEN** el sitemap contiene `https://www.ticketek.com.ar/divididos/teatro-gran-rex`
- **THEN** la etapa produce el par (`divididos`, `teatro-gran-rex`) con esa URL como origen

#### Scenario: Sección del sitio descartada

- **WHEN** el sitemap contiene `https://www.ticketek.com.ar/musica/jazz`
- **THEN** la URL se descarta con el motivo de sección, no como par

#### Scenario: Página suelta descartada

- **WHEN** el sitemap contiene `https://www.ticketek.com.ar/la-renga`
- **THEN** la URL se descarta por no tener dos segmentos, y el par `la-renga/estadio-tomas-duco`,
  si está, se conserva por separado

#### Scenario: Par repetido entre sitemaps

- **WHEN** el mismo par aparece en dos sitemaps hijos
- **THEN** queda un único par en la salida y el segundo se cuenta como duplicado

### Requirement: Instantánea de etapa persistente y refresco independiente

Cada etapa de construcción SHALL persistir su instantánea en un archivo de texto versionado, con
la trazabilidad de origen por fila (URL de origen, fuente y fecha de consulta) y escritura
atómica. Refrescar una etapa SHALL reemplazar solo la instantánea de esa etapa, sin modificar las
demás ni el SQLite del dataset.

#### Scenario: Refresco de la etapa de pares

- **WHEN** se corre la extracción de pares con una fecha de consulta nueva
- **THEN** `pares.csv` se reemplaza en forma atómica con las filas de la nueva consulta y ninguna
  otra instantánea cambia

#### Scenario: Descarga fallida

- **WHEN** la descarga del sitemap falla o responde un error HTTP
- **THEN** la etapa termina con error y la instantánea anterior queda intacta

### Requirement: Fuentes nacionales descargadas por recurso y preservadas

La etapa de fuentes nacionales SHALL descargar los recursos fijados por ID del CKAN del SINCA
(salas, centros culturales, casas y fiestas), preservar el archivo crudo byte a byte y registrar
su procedencia (URL, fecha de consulta, licencia y sha256). Un recurso SHALL poder refrescarse
sin tocar los demás, y una descarga fallida SHALL NOT regenerar las salidas.

#### Scenario: Crudo preservado y verificable

- **WHEN** se descarga el recurso de salas de teatro
- **THEN** el CSV queda en `crudo/` idéntico a lo servido y su sha256 coincide con `metadatos.json`

#### Scenario: Refresco de un solo recurso

- **WHEN** se refresca solo el recurso de fiestas
- **THEN** se reemplazan su crudo y su metadato, y los crudos de lugares no cambian

### Requirement: Normalización de fuentes sin inventar datos

La normalización SHALL decodificar cada archivo, resolver la provincia por el código de la
fuente, validar coordenadas y conservar la capacidad tal cual viene (vacía si falta). Los
asistentes aproximados históricos de las fiestas SHALL preservarse como dato histórico y nunca
interpretarse como capacidad de un recinto.

#### Scenario: Capacidad faltante queda vacía

- **WHEN** una sala del recurso no trae capacidad
- **THEN** la fila normalizada conserva la capacidad vacía, sin estimación

#### Scenario: Asistentes no son capacidad

- **WHEN** una fiesta trae asistentes aproximados
- **THEN** el valor queda en `asistentes_aprox` y la fila no tiene capacidad asignada

### Requirement: Resolución de lugares priorizando la instantánea nacional

La etapa de lugares SHALL buscar primero en la instantánea nacional, por nombre y variantes, y
aceptar solo si hay un único recinto. Con varios, SHALL desempatar con Wikidata por coordenadas;
sin desempate el resultado es `ambiguo`. Cada fila SHALL conservar su fuente de origen.

#### Scenario: Match nacional por variante de nombre

- **WHEN** el slug es `teatro-gran-rex` y el SINCA registra la sala como «Gran Rex» en una única provincia
- **THEN** se resuelve con los datos del SINCA, sin consultar a Wikidata si la capacidad ya viene

#### Scenario: Homónimos en varias provincias

- **WHEN** el nombre existe en salas de dos provincias y Wikidata no desempata por coordenadas
- **THEN** el estado es `ambiguo` y no se acepta ningún recinto

#### Scenario: Enriquecimiento sin reemplazar lo oficial

- **WHEN** el match del SINCA no trae capacidad y Wikidata resuelve el mismo lugar con P1083
- **THEN** la capacidad se completa desde Wikidata marcada como tal; si el SINCA ya traía capacidad, no se toca

### Requirement: Semillas de fiestas con mapeo explícito de temáticas

La etapa de semillas SHALL convertir la instantánea de fiestas del SINCA conservando la
categoría y las temáticas originales, y asignar un género de la taxonomía solo cuando la
temática lo permite por las reglas explícitas del mapeo (folclore, carnaval). Sin
correspondencia honesta, el género SHALL quedar vacío con su motivo, no forzado.

#### Scenario: Fiesta folclórica mapeada

- **WHEN** la temática principal es «Folclórico» y hay mes habitual
- **THEN** la semilla lleva `musica/folklore`, conserva su temática original y es utilizable

#### Scenario: Fiesta sin correspondencia

- **WHEN** la temática es religiosa y no hay secundaria mapeable
- **THEN** `genero_asignado` queda vacío con motivo `sin-correspondencia` y no es utilizable

### Requirement: Separación entre dato histórico y atributo sintético

Cada semilla SHALL distinguir lo histórico real (localidad, provincia, coordenadas, mes
habitual, duración, periodicidad, asistentes históricos) de lo que la generación deberá
sintetizar (fecha, hora, lugar, descripción, sectores, precios, inicio de venta, productora).
Los asistentes históricos SHALL NOT usarse como capacidad y ningún recinto SHALL presumirse.
Las semillas sin artistas asociados por su naturaleza SHALL marcarse `artistas_requeridos=no`.

#### Scenario: Asistentes históricos preservados

- **WHEN** una fiesta trae asistentes aproximados de ediciones pasadas
- **THEN** quedan en `asistentes_aprox_historico` y la semilla no tiene capacidad asignada

#### Scenario: Celebración sin artistas

- **WHEN** la temática es religiosa, cívica o productiva
- **THEN** `artistas_requeridos` es `no`, sin exigir intérpretes para esa semilla

### Requirement: Lugares sintéticos con referencia y capacidad estimada marcada

Un lugar generado para una semilla sin recinto identificado SHALL ser `sintetico`, SHALL citar
la referencia de su semilla y SHALL marcar su capacidad como estimada. La capacidad sintética
SHALL derivarse de forma acotada y trazable (nunca de equiparar asistentes históricos con
ocupación simultánea) y ningún recinto real SHALL atribuirse por mera proximidad geográfica.

#### Scenario: Lugar sintético de una fiesta sin recinto

- **WHEN** la generación ubica una fiesta en una localidad sin sala del SINCA reutilizable
- **THEN** crea un lugar `sintetico` con la referencia de la semilla y la capacidad estimada marcada

#### Scenario: Lugar sintético sin referencia

- **WHEN** un lugar marcado `sintetico` no trae referencia o no marca la estimación
- **THEN** la validación de calidad lo rechaza

### Requirement: Generador reproducible con muestreo estratificado

El generador SHALL producir un dataset ampliado con cantidad parametrizable (objetivo inicial
1.500, máximo 5.000) combinando semillas de fiestas y pares Ticketek resueltos, con muestreo
sembrado estratificado por provincia y cuotas por fuente flexibles según disponibilidad real.
Los lugares asociados a fiestas por proximidad SHALL identificarse como sintéticos y las
ediciones adicionales SHALL diferir en fecha de su semilla, sin duplicados exactos.

#### Scenario: Misma semilla, mismo dataset

- **WHEN** se genera dos veces con la misma cantidad y semilla
- **THEN** los eventos generados son idénticos fila por fila

#### Scenario: Pool insuficiente para una cuota

- **WHEN** la cuota de pares supera los pares elegibles resueltos
- **THEN** se generan todos los elegibles, el faltante se cubre con fiestas y el déficit
  queda asentado en el reporte de generación

#### Scenario: Asociación sintética por proximidad

- **WHEN** una fiesta se ubica en un recinto del SINCA de su misma localidad
- **THEN** la trazabilidad marca la asociación como sintética, nunca como verificada

### Requirement: Resolución inequívoca de lugares en Wikidata

La etapa de lugares SHALL aceptar un candidato solo si exactamente un resultado de la búsqueda
supera el filtro de Argentina (país P17 o coordenadas en el territorio); con más de uno el
resultado es `ambiguo` y con ninguno, descartado con motivo. La capacidad estimada SHALL quedar
marcada como tal, y el tipo de sala estimado también. No se restringe la nacionalidad de los
artistas asociados.

#### Scenario: Lugar resuelto con capacidad real

- **WHEN** un único candidato tiene coordenadas en Argentina y P1083
- **THEN** queda `resuelto` con ciudad, provincia, tipo de sala y capacidad real (no marcada)

#### Scenario: Lugar ambiguo

- **WHEN** dos candidatos superan el filtro de Argentina (p. ej. teatros homónimos)
- **THEN** el estado es `ambiguo` y no se elige ninguno

#### Scenario: Capacidad estimada marcada

- **WHEN** el candidato resuelto no tiene P1083
- **THEN** la capacidad se estima por tipo de sala con `capacidad_estimada` activa

### Requirement: Resolución inequívoca de artistas y géneros

La etapa de artistas SHALL aceptar un candidato solo si exactamente un resultado que no sea una
obra (álbum, canción, discografía) tiene un género P136 mapeable a la taxonomía del dataset. Los
géneros crudos de Wikidata SHALL conservarse en la instantánea aunque no mapeen. El origen del
artista SHALL registrarse como dato, sin filtrar por nacionalidad.

#### Scenario: Artista resuelto con género mapeable

- **WHEN** la banda tiene P136 «rock alternativo» y es el único resultado no-obra con género
- **THEN** queda `resuelto` con `musica/rock` en `generos` y el crudo en `generos_wikidata`

#### Scenario: Álbum con género no cuenta

- **WHEN** el género mapeable lo aporta solo el álbum homónimo y la banda no tiene P136
- **THEN** el artista no se resuelve por ese álbum (queda `sin_genero` o `ambiguo` según el resto)

#### Scenario: Sin género mapeable

- **WHEN** ningún resultado no-obra tiene género mapeable
- **THEN** el estado es `sin_genero` y se conservan los géneros crudos encontrados

### Requirement: Resolución reanudable y cortesía con la fuente

Las etapas de resolución SHALL espaciar las consultas a Wikidata (mínimo 1 s entre peticiones,
parametrizable), reintentar ante 429/5xx con `Retry-After` y un máximo de intentos acotado, y
persistir el estado por candidato apenas se resuelve. Reanudar SHALL NOT reconsultar lo ya
procesado ni tocar las instantáneas de las demás etapas.

#### Scenario: Corrida interrumpida y reanudada

- **WHEN** una corrida se corta después de resolver algunos candidatos y se relanza igual
- **THEN** continúa desde el estado guardado y los candidatos ya procesados no se vuelven a pedir

#### Scenario: Error persistente de la fuente

- **WHEN** Wikidata responde 429 o 5xx más allá de los reintentos
- **THEN** la etapa termina con error, el estado queda guardado para reanudar y la instantánea
  anterior no se reemplaza

#### Scenario: Trazabilidad de una fila

- **WHEN** se lee cualquier fila de la instantánea de pares
- **THEN** indica la URL exacta de la que salió, el sitemap que la contenía, la fuente
  `sitemap-ticketek` y la fecha de consulta
