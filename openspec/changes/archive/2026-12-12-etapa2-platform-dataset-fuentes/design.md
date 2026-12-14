## Context

La fase 1 dejó el dataset como un SQLite derivado de instantáneas de texto (`datos/instantaneas/`),
ensamblado sin red, y un cargador que publica por las APIs de identity y catalog. La spec del
dataset (`.scratch/dataset-eventos-ar/spec.md`) prevé para la fase 2 un **constructor por etapas**:
cada etapa lee una fuente real, escribe una instantánea versionada y la siguiente etapa consume
esa instantánea. La reconstrucción desde las instantáneas no usa red ni LLM, y cada etapa puede
refrescarse por separado.

La investigación del 2026-12-09 descartó las APIs comerciales (Ticketmaster no cubre Argentina;
las ticketeras locales no publican API). Lo abierto y utilizable es el sitemap de Ticketek:
`https://www.ticketek.com.ar/sitemap.xml` es un índice a dos sitemaps hijos, su `robots.txt`
permite el acceso general y declara ese sitemap. Las URLs útiles tienen la forma
`/<artista>/<lugar>`; el resto son secciones, páginas de artista o de lugar sueltas y URLs viejas.

Decisiones de alcance ya tomadas para la fase 2 (2026-12-11): objetivo inicial de 1.500 eventos
parametrizable hasta 5.000; descripciones por plantillas deterministas (sin LLM); resolución
inequívoca o descarte, sin restringir la nacionalidad de los artistas; instantáneas persistentes
con refresco independiente por etapa.

## Goals / Non-Goals

**Goals:**

- Que la primera etapa (pares) exista ya, con su instantánea persistente, trazabilidad por fila y
  descartes contabilizados, para que las etapas siguientes (resolución, generación) consuman un
  insumo estable sin volver a leer la fuente.
- Que ningún test dependa de la red: la extracción se prueba con XML grabado y transporte simulado.

**Non-Goals:**

- Resolver lugares o géneros contra Wikidata/BA Data (incremento siguiente).
- Generar eventos, descripciones o cargar datos en catalog (incrementos siguientes).
- Mantener una cartelera al día: la instantánea es una foto de la fuente en la fecha de consulta.
- Abrir páginas de Ticketek más allá de los archivos sitemap declarados.

## Decisions

### 1. Un paquete de construcción por etapas, separado de la carga

Se crea `ticketera_eventos_ar/construccion/` con un módulo por etapa. La primera es `pares.py`.
Las etapas escriben en `datos/etapas/` (una carpeta por construcción, distinta de
`datos/instantaneas/`, que sigue siendo el insumo directo del ensamblado). Cada etapa se corre con
su propio comando (`extraer-pares` en este incremento) y reescribe solo su instantánea: ese es el
refresco independiente.

*Alternativa descartada:* un único script que baje todo y escriba el SQLite. Mezcla fuente,
resolución y generación, y cualquier cambio de una fuente obliga a releer todas.

### 2. Solo sitemaps, siguiendo el robots.txt

La etapa lee el índice declarado (`sitemap.xml`), sigue a sus hijos si la raíz es un
`sitemapindex`, y trata cada `loc` como un candidato. No sigue enlaces, no abre páginas de
artista ni de lugar, y no usa credenciales. La extracción pura trabaja sobre la lista de
`(url, sitemap)` ya descargada, así se testea sin red.

### 3. Pares de exactamente dos segmentos, con descarte motivado

Un `loc` es candidato a par si su path tiene exactamente dos segmentos no vacíos. Cada URL cae en
una sola categoría, y el resumen cuadra: `urls_totales = pares + descartes`.

| Categoría | Regla |
|---|---|
| `par` | Dos segmentos, ninguno es una sección conocida y ambos son slugs válidos |
| `seccion` | El primer segmento es una sección del sitio (`musica`, `teatro`, `deportes`, `familia`, `especiales`, `newsite`, `content`) |
| `sin_par` | La profundidad no es dos (raíz, página suelta de artista o lugar, URLs viejas de tres segmentos) |
| `slug_invalido` | Algún segmento no cumple la forma de slug (`a-z0-9` y guiones) tras normalizar |
| `duplicado` | El par `(artista, lugar)` ya apareció |

Los slugs se normalizan a minúsculas y sin espacios. La lista de secciones es una constante del
módulo: es el conocimiento mínimo del sitio para no confundir `musica/jazz` con un artista
llamado "musica" en un lugar llamado "jazz". Un par falso que supere este filtro es un problema
de la etapa de resolución, que descarta lo que no puede resolver; esta etapa no adivina.

### 4. Instantánea CSV con trazabilidad por fila

`datos/etapas/pares.csv`, ordenada por `(artista, lugar)`, columnas:

`artista,lugar,url_origen,sitemap,fuente,fecha_consulta`

`url_origen` es la URL exacta del sitemap, `sitemap` el archivo hijo de donde salió, `fuente` es
`sitemap-ticketek` y `fecha_consulta` la fecha de la corrida en hora de Argentina. La escritura es
atómica (temporal + `os.replace` en la misma carpeta), como en el ensamblado: un corte a mitad de
descarga nunca deja una instantánea truncada; si la descarga falla, el archivo anterior queda
intacto.

### 5. Sin dependencias nuevas ni claves

El paquete ya declara `httpx` (lo usa el cargador). La etapa de pares no necesita grupo opcional
de dependencias ni variables de entorno. El transporte HTTP es inyectable para tests
(`httpx.MockTransport`), igual que en el cargador.

### 6. Resolución inequívoca contra Wikidata, con cliente cortés y reanudable

Las etapas de lugares y artistas consultan la API de Wikidata (`wbsearchentities` +
`wbgetentities`) con el cliente de `construccion/wikidata.py`: User-Agent identificable,
espaciado mínimo de 1 s entre consultas, y reintentos acotados (4 intentos) ante 429/5xx y
errores de transporte respetando `Retry-After`. No hay claves: la API es abierta.

Se acepta un candidato solo si es **inequívoco** bajo una regla dura y auditable:

- **Lugares:** exactamente un resultado pasa el filtro de Argentina (P17 = Q414 o coordenadas en
  la caja del país, y nunca P17 de otro país). La ciudad/provincia sale de la cadena P131, con
  Q1486 (Buenos Aires) interpretado como ciudad de Buenos Aires en la CABA. El tipo de sala sale
  del P31 (QID o etiqueta) y la capacidad del P1083; lo que falta se estima por tipo de sala y
  queda marcado (`capacidad_estimada` / `tipo_estimado`), nunca disfrazado de dato real.
- **Artistas:** exactamente un resultado no-obra (fuera álbumes, canciones y discografías, que
  también tienen género en Wikidata) tiene un género P136 mapeable a la taxonomía. El mapeo es
  por etiqueta normalizada con lista explícita; los géneros crudos se conservan en la instantánea
  para medir cobertura. Sin restricción de nacionalidad: el origen (P495) es un dato, no un filtro.

El estado de cada corrida es un JSON junto a la instantánea (`<etapa>-estado.json`, fuera de git)
que se reescribe tras cada candidato: una interrupción se reanuda sin reconsultar lo ya resuelto,
y la instantánea solo se reemplaza al terminar la corrida.

La primera corrida real fue controlada (50 lugares y 100 artistas, mitad frecuentes y mitad de
cola): resolvió el 12 % de los lugares y el 22 % de los artistas (46 % entre los frecuentes), con
cobertura de capacidad real baja en lugares (2 de 6) y de géneros concentrada en rock. La
conclusión operativa es que Wikidata solo no alcanza para el volumen de la fase 2 — los recintos
más frecuentes de la cartelera (Niceto, Quality Espacio) ni siquiera tienen entidad — y que el
complemento (BA Data, curaduría) es tema del incremento de generación, no de este filtro.

### 7. Fuentes nacionales (SINCA) como fuente principal de lugares y fiestas

El portal `datos.cultura.gob.ar` (CKAN del SINCA, CC-BY-4.0) aporta salas de teatro (1.364),
centros culturales (1.067), casas del Bicentenario (133) y fiestas/festivales (3.255), todos con
coordenadas válidas en las 24 provincias. `datos.gob.ar` es la misma federación CKAN (el slug
histórico `cultura-mapa-cultural-espacios-culturales` ya no existe; el vigente es
`espacios-culturales-argentina-sinca`). YVERA/SINTA quedó descartada para esta etapa: responde
403 de Cloudflare incluso en su API, sin acceso programático verificable.

La descarga se fija por **ID de recurso** de CKAN (no por URL de archivo, que puede cambiar), y
se preserva el CSV crudo byte a byte junto a un `metadatos.json` (URL, fecha de consulta,
modificado del recurso, tamaño y sha256): los crudos van como `binary` en git para que el hash
verifique siempre. La normalización decodifica UTF-8/latin-1 según el archivo, resuelve la
provincia por el código de dos dígitos de la fuente —cuya asignación para 14/18/22/26 se verificó
contra el texto de provincia y las coordenadas fila por fila (14=Córdoba, 18=Corrientes,
22=Chaco, 26=Chubut en el SINCA)— y valida coordenadas contra la caja de Argentina.

Dos reglas de honestidad de datos: la capacidad faltante queda **vacía** (esta etapa no estima;
estimar es trabajo de la generación), y `asistentes_aprox` de fiestas se preserva como dato
histórico, nunca como capacidad de recinto (las fiestas ni siquiera tienen columna de capacidad).

El orden de resolución queda: **SINCA primero** para lugares (match por nombre normalizado y
localidad), Wikidata como enriquecimiento (QID y capacidad real), y Ticketek como origen de los
pares artista–lugar. El cruce efectivo y las fiestas como semilla de eventos son los incrementos
B y C siguientes; este incremento solo deja las instantáneas descargadas y normalizadas.

### 8. Semillas de fiestas: mapeo explícito y separación histórico/sintético

Las fiestas del SINCA entran como **semillas** (`construccion/fiestas.py` →
`semillas-fiestas.csv`), no como eventos: conservan categoría y temáticas originales, suman el
género de la taxonomía solo cuando la temática lo permite (folclore por temática folclórica,
tradicional o de pueblos originarios; cuarteto para carnavales — heurísticas explícitas y
revisables en el código), el mes habitual convertido a número, y las marcas
`utilizable`/`motivo_no_utilizable`, `artistas_requeridos` (no/ opcional) y
`campos_por_generar`. Los asistentes aproximados se preservan renombrados a
`asistentes_aprox_historico` y nunca alimentan una capacidad. Resultado de la primera corrida:
963/3.243 con género mapeado y 791 utilizables (género + mes), en las 24 jurisdicciones.

**Compatibilidad con el modelo vigente — incompatibilidades detectadas (no se modifica el
esquema en este incremento):**

| Requisito actual (`platform/event-dataset` + `calidad.py`) | Semilla de fiesta | Resolución en la generación |
|---|---|---|
| Todo evento necesita ≥1 artista (`validar_referencias`) | La mayoría son celebraciones comunitarias sin artistas (`artistas_requeridos=no` en 2.358) | Cambio de spec/esquema: permitir eventos sin artista para semillas marcadas `no`; para `opcional`, adjuntar artista solo si se resuelve |
| Lugar completo: dirección, capacidad >0, tipo de sala (`validar_lugares`) | Solo localidad + coordenadas, sin recinto | Resolver primero un lugar del SINCA en la localidad; si no hay, crear lugar sintético con su tipo/capacidad marcados — sin asumir aire libre |
| Fecha, hora e inicio de venta en ventana (`validar_fechas`) | Mes habitual real (71 % de las filas; "s/d" en 915) | Fecha/hora sintéticas dentro del mes habitual; venta anterior al inicio |
| Descripción ≤1000 (obligatoria) | La instantánea trae la nota cruda, no una descripción | Plantilla determinista en la generación |
| Sectores con precios múltiplos de 500 | Sin sectores ni precios | Sintéticos por plantilla según el lugar generado; prohibido derivarlos de asistentes |
| Evento con `fuente=sintetico` (`validar_fuentes`) | La fiesta es real, la instancia generada no | OK: el evento generado se marca sintético y la semilla conserva la referencia SINCA |

### 9. Ajustes previos a la generación: calidad y taxonomía, sin tocar el esquema

Revisión previa a la generación (dic. 2026) con tres conclusiones:

1. **Cero artistas no requiere cambio de esquema.** La tabla `evento_artista` admite cero filas
   y ensamblador, lectura y cargador ya producen/aceptan listas vacías; el único obstáculo era
   la regla de calidad «necesita al menos un artista» y el texto del requirement. Se elimina la
   regla (MODIFIED en el delta) y las fiestas comunitarias quedan válidas sin intérpretes.
2. **Lugares sintéticos tampoco requieren esquema nuevo.** `Lugar` ya tiene `fuente`,
   `referencia` y `capacidad_estimada`; la regla de calidad ahora admite `sintetico` solo con
   referencia a la semilla y estimación marcada. La capacidad sintética se acota en
   `construccion/fiestas.capacidad_sintetica()`: de asistentes históricos solo una fracción de
   simultaneidad (0,25, porque la asistencia es acumulada) entre 200 y 20.000, o default por
   tipo de sala; la regla de procedencia se devuelve junto al valor.
3. **La taxonomía se extiende con datos, no con esquema.** Nueve géneros nuevos
   (`fiesta/carnaval|patronal|tradicional|originarios`, `cultura/aniversario|artistica|
   gastronomica|productiva|general`) en `generos.csv`. Revisados los seis tipos de Catalog
   (concierto, jazz, teatro, electrónica, folk, danza), **ninguno describe ferias, exposiciones
   ni celebraciones comunitarias**: se mapean al más cercano —folk (tradición popular) para las
   celebraciones y ferias, teatro para lo artístico— y la precisión queda en el género del
   dataset más la temática original del SINCA, que la semilla conserva. Es una limitación
   permanente mientras Catalog no suma tipos: el `tipo_catalog` de una feria gastronómica dice
   «folk», no «gastronomía». El carnaval dejó de mapear a cuarteto.

El mes faltante (915 semillas) se asigna por hash del slug con la distribución observada en la
fuente (carnavales solo feb/mar), marcado `mes_fuente=generado-semilla`; el mes real conserva
`mes_fuente=sinca`. Con género siempre asignable y mes siempre asignable, las 3.243 fiestas
quedan utilizables, y la generación futura solo sintetiza fecha/lugar/descripción/sectores.

### 10. Generador reproducible con muestreo estratificado y ediciones

El generador (`construccion/generacion.py`, comando `generar-eventos`) produce un dataset
ampliado independiente en `datos/generado/` (instantáneas + SQLite + `reporte-generacion.json`),
sin pisar la fase 1: parte de sus géneros/productoras/personas curados, los expande a 40
productoras y 300 personas con semilla, e incluye sus 31 eventos. La cantidad es parametrizable
(100–5.000, objetivo inicial 1.500) con muestreo estratificado por provincia (pesos de raíz
cuadrada) dentro de cada fuente y orden por hash de la semilla —misma entrada, mismo dataset,
verificado byte a byte—; si la cantidad supera los pools únicos, se generan **ediciones**
adicionales de las mismas semillas con otra fecha sembrada, nunca filas repetidas.

Cuotas por fuente flexibles 70/30 (fiestas/pares) con redistribución asentada: la primera
corrida real lo necesitó —el pool de pares elegible tras la fase 0 (200 artistas frecuentes
resueltos contra Wikidata + lugares inequívocos SINCA/curados/Wikidata offline) quedó en 174,
contra 441 pedidos, y el faltante lo absorbieron las fiestas (1.295). Forzar la cuota habría
exigido inventar artistas o recintos; se reporta el déficit en el reporte de generación.

Por fuente: las fiestas toman lugar SINCA de la misma localidad cuando existe (asociación
**sintética por proximidad**, así marcada siempre) o lugar sintético nuevo/reutilizado por
localidad con capacidad estimada acotada; los pares exigen artista y lugar ya resueltos
(asociación histórica de Ticketek, evento futuro sintético). Sectores por plantilla según tipo
de sala con tope de numerados parametrizable (1.500 por defecto), precios por bandas de clase,
descripciones por plantilla sin hechos nuevos. Volumen de la primera corrida: 3.004 sectores y
755.130 asientos numerados para 1.500 eventos.

## Risks / Trade-offs

- **[El sitemap mezcla URLs vigentes y viejas]** → La instantánea conserva todo lo que pasa el
  filtro, con su URL de origen; la etapa de resolución descarta lo que no resuelve. Mejor de
  más como insumo que de menos, porque descartar acá es irreversible sin releer la fuente.
- **[Secciones no reconocidas generan pares falsos]** → Son pocos y visibles: la etapa siguiente
  los descarta al no resolver el lugar. La constante de secciones se ajusta con datos, no a priori.
- **[La fuente cambia entre consultas]** → Es una instantánea fechada, no una vista viva: regenerar
  es correr el comando de la etapa, y el diff del CSV muestra qué cambió.
- **[Tamaño del CSV]** → Miles de filas cortas; sin problema para el repo y mucho más revisable
  que el XML crudo (que no se versiona).

## Migration Plan

Incremento aditivo, sin migraciones ni cambios de servicios:

1. Consulta real controlada al sitemap y volcado de la instantánea versionada.
2. Tests de extracción con XML grabado (sin red en CI).
3. Los incrementos siguientes (resolución, generación, medición de carga con 200 eventos) se
   agregan como tareas de este mismo change antes de archivarlo.

**Rollback:** quitar `construccion/`, el script `extraer-pares` y `datos/etapas/pares.csv`.
