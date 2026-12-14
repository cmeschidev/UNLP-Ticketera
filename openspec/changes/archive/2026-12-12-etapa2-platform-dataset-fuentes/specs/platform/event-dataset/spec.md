## MODIFIED Requirements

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

## ADDED Requirements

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
