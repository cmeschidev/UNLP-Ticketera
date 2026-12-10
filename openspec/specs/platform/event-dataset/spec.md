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
productora, género principal, uno o más artistas en orden y uno o más sectores. Cada sector SHALL tener
nombre, si es numerado, forma y precio en ARS. La forma es filas y asientos por fila si es numerado, o
cupo si no lo es. El dataset MUST NOT guardar los asientos expandidos.

#### Scenario: Evento completo

- **GIVEN** el dataset versionado
- **WHEN** se lee cualquier evento
- **THEN** tiene título, descripción, fecha, hora, inicio de venta, lugar, productora, género principal,
  al menos un artista y al menos un sector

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
sector numerado SHALL tener 10 asientos por fila (restricción vigente de catalog y sales) y hasta 10.000
asientos. Un sector no numerado SHALL tener hasta 100.000 de cupo.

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
