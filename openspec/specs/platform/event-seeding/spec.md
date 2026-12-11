# platform/event-seeding Specification

## Purpose

Define la carga del dataset de eventos en un entorno de tiketeAR a través de las APIs públicas de
identity y catalog, como lo haría la gente real. Cubre los owners por productora, la publicación, el
ajuste de fechas y precios, el respeto de los límites de los servicios, el registro por corrida y el
resumen de la carga.

## Requirements

### Requirement: Comando de carga

El paquete SHALL ofrecer el comando `cargar-eventos`. Recibe las URLs de identity y catalog y las
credenciales del admin, que también se leen de variables de entorno. Usa solo las APIs públicas de los
servicios y MUST NOT escribir en sus bases.

#### Scenario: Carga de un subconjunto

- **GIVEN** un entorno con identity y catalog levantados
- **WHEN** se corre `cargar-eventos --eventos 10`
- **THEN** se cargan 10 eventos del dataset y el comando termina con código 0

### Requirement: Selección de eventos

El comando SHALL cargar `--eventos <N>` eventos, o todos con `--todos`, del dataset versionado o de
`--dataset <ruta>`. El subconjunto SHALL elegirse de forma reproducible con `--semilla`. Las opciones
inválidas MUST rechazarse antes de llamar a ningún servicio.

#### Scenario: Subconjunto reproducible

- **WHEN** se corre dos veces con `--eventos 10` y la misma semilla, en corridas distintas
- **THEN** las dos corridas cargan los mismos 10 eventos del dataset

#### Scenario: Opciones inválidas

- **WHEN** se pasa `--eventos 0`, un porcentaje de borradores fuera de 0–100 o un factor de precios no
  positivo
- **THEN** el comando falla antes de llamar a ningún servicio, con un mensaje que nombra la opción

### Requirement: Owners por productora

Por cada productora de los eventos a cargar, el cargador SHALL crear una cuenta con el rol
`event_owner`:

1. inicia sesión como admin;
2. registra la cuenta con un email que contiene el slug de la productora y el id de corrida;
3. le asigna `event_owner` como admin;
4. inicia sesión con esa cuenta.

Cada evento MUST crearse con el token del owner de su productora.

#### Scenario: Owner creado

- **GIVEN** una corrida `c1` que carga eventos de la productora `sur-produce`
- **WHEN** termina la carga
- **THEN** en identity existe la cuenta `productora-sur-produce+c1@ticketera.local` con el rol
  `event_owner` y sin `customer`
- **AND** los eventos de esa productora pertenecen a esa cuenta en catalog

#### Scenario: Credenciales de admin inválidas

- **WHEN** el login del admin responde 401
- **THEN** el comando termina con un error que lo explica, sin crear owners ni eventos

#### Scenario: El email del owner ya existe

- **GIVEN** que identity responde 409 al registrar la cuenta de una productora en una corrida nueva
- **WHEN** el cargador la procesa
- **THEN** marca como fallidos los eventos de esa productora, con el motivo, y sigue con las demás

### Requirement: Adaptación al contrato de catalog

Cada evento SHALL enviarse a `POST /api/v1/owner/events` con:

- `nombre` (el título), `descripcion`, `lugar` (el nombre del lugar) y `direccion`, armada con la
  dirección, la ciudad y la provincia;
- fecha y hora de inicio e `inicio_venta` con zona horaria;
- `tipo`, según la correspondencia del género principal;
- sus sectores, con nombre, numerado o no, capacidad, precio y `asientos_por_fila` solo en los
  numerados.

Los textos MUST respetar los límites de catalog. No se envían imágenes.

#### Scenario: Cuerpo aceptado por catalog

- **WHEN** se arma el cuerpo de cualquier evento del dataset
- **THEN** catalog lo acepta con 201

#### Scenario: Género sin tipo propio

- **GIVEN** un evento de género `musica/cuarteto`
- **WHEN** se carga
- **THEN** llega a catalog con tipo `concierto`

### Requirement: Publicación y borradores

El cargador SHALL publicar cada evento creado con `POST /api/v1/owner/events/{id}/publish`, salvo un
porcentaje que deja en borrador según `--borradores` (5 % por defecto), elegido de forma reproducible
con la semilla.

#### Scenario: Eventos publicados visibles

- **WHEN** termina una carga de 20 eventos con 0 % de borradores
- **THEN** los 20 aparecen en el listado público de catalog

#### Scenario: Borradores no publicados

- **WHEN** termina una carga de 20 eventos con 25 % de borradores
- **THEN** 5 quedan en borrador y no aparecen en el listado público, y 15 sí aparecen

#### Scenario: Publicación rechazada

- **GIVEN** que catalog responde 409 al publicar un evento
- **WHEN** el cargador lo procesa
- **THEN** el evento queda registrado como fallido, con el motivo que dio catalog, y la carga sigue

### Requirement: Corrimiento de fechas

Antes de enviar los eventos, el cargador SHALL correr todas sus fechas y su inicio de venta la misma
cantidad de días, siempre múltiplo de 7. Así cada evento conserva su día de la semana y su hora, y el
primer evento a cargar cae entre 7 y 13 días después del día de la carga.

#### Scenario: Día de la semana conservado

- **GIVEN** un evento del dataset un sábado a las 21:00
- **WHEN** se carga en cualquier fecha
- **THEN** llega a catalog un sábado a las 21:00, en el futuro

#### Scenario: Primer evento cercano

- **WHEN** se carga el dataset sin `--estacionalidad`
- **THEN** el evento más temprano queda entre 7 y 13 días después del día de la carga

### Requirement: Estacionalidad

Con `--estacionalidad`, el corrimiento SHALL ser múltiplo de 364 días: la menor cantidad de años que
deje todos los eventos en el futuro. Así cada evento conserva aproximadamente su mes.

#### Scenario: Festival de enero

- **GIVEN** un festival del dataset en enero
- **WHEN** se carga en septiembre con `--estacionalidad`
- **THEN** llega a catalog en un enero futuro, o a fines de diciembre por el corrimiento de 364 días, y
  en el mismo día de la semana

### Requirement: Venta abierta al cargar

Si después de correr las fechas el inicio de venta de un evento queda en el pasado, el cargador SHALL
usar el momento de la carga.

#### Scenario: Venta en el pasado

- **GIVEN** un evento que, corrido, empieza en 8 días y cuya venta empezaba 30 días antes
- **WHEN** se carga
- **THEN** llega a catalog con la venta iniciada en el momento de la carga

### Requirement: Ajustes de precios y numerados

El cargador SHALL multiplicar cada precio por `--factor-precios` (1 por defecto) y redondearlo al
múltiplo de 500 más cercano, con un mínimo de 500.

Con `--tope-numerados N`, la suma de los asientos numerados de cada evento MUST NOT superar N. Para
eso se reducen proporcionalmente las filas de sus sectores numerados, conservando 10 asientos por fila
y al menos una fila por sector. Los sectores no numerados no cambian.

#### Scenario: Factor de precios

- **GIVEN** un sector de 12.000 ARS
- **WHEN** se carga con `--factor-precios 1.3`
- **THEN** llega a catalog con 15.500 ARS

#### Scenario: Tope de numerados

- **GIVEN** un evento con dos sectores numerados de 3.000 y 1.000 asientos
- **WHEN** se carga con `--tope-numerados 400`
- **THEN** llegan con 300 y 100 asientos, con 10 asientos por fila

### Requirement: Límites de identity y vencimiento de tokens

El cargador SHALL espaciar sus inicios de sesión para no superar 30 por minuto, el límite por IP de
identity. Si catalog responde 401 por un token vencido, MUST renovar la sesión de ese owner y
reintentar una vez la operación. Si identity responde 429, MUST esperar lo que indique la respuesta, o
un minuto si no indica nada, y reintentar.

#### Scenario: Muchas productoras

- **GIVEN** una carga con 40 productoras
- **WHEN** se crean sus owners
- **THEN** en ninguna ventana de 60 segundos hay más de 30 inicios de sesión
- **AND** identity no responde 429

#### Scenario: Token vencido durante la carga

- **GIVEN** que catalog responde 401 al crear un evento porque el token del owner venció
- **WHEN** el cargador lo procesa
- **THEN** renueva la sesión de ese owner, reintenta y el evento se crea una sola vez

### Requirement: Concurrencia

El cargador SHALL procesar eventos en paralelo, hasta `--concurrencia` a la vez (1 por defecto). Un
error en un evento MUST NOT cortar la carga de los demás: queda registrado como fallido con su motivo.

#### Scenario: Error puntual

- **GIVEN** que catalog responde 500 al crear uno de 10 eventos
- **WHEN** termina la carga
- **THEN** 9 eventos quedan cargados y 1 registrado como fallido con su motivo

#### Scenario: Catalog caído

- **GIVEN** que catalog no responde
- **WHEN** se corre la carga
- **THEN** cada evento queda registrado como fallido con un error de conexión, el comando termina con un
  código distinto de 0 y el registro permite reanudar después

### Requirement: Registro por corrida

El cargador SHALL guardar el registro de cada corrida (`--corrida <id>`, generado si se omite) en un
archivo JSON fuera del repositorio. Para cada evento guarda su id en catalog, el owner y su estado
(creado, publicado, en borrador o fallido con el motivo). El registro se actualiza a medida que avanza
la carga, de modo que un corte no pierda lo hecho.

#### Scenario: Registro tras un corte

- **GIVEN** una carga cortada después de crear 6 de 10 eventos
- **WHEN** se lee el registro
- **THEN** figuran los 6 eventos con su id en catalog y su estado

### Requirement: Reanudación

Al correr de nuevo con el mismo id de corrida, el cargador SHALL:

- reutilizar los owners registrados;
- saltear los eventos publicados o en borrador;
- publicar los que quedaron creados;
- reintentar los fallidos.

Con un id nuevo, SHALL crear owners nuevos y cargar todo de nuevo, sin chocar con corridas anteriores.

#### Scenario: Reanudar una carga cortada

- **GIVEN** una corrida `c1` que se cortó después de cargar 6 de 10 eventos
- **WHEN** se corre otra vez con `--corrida c1`
- **THEN** se cargan solo los 4 que faltan, sin duplicar eventos ni owners

#### Scenario: Evento creado pero no publicado

- **GIVEN** que una corrida se cortó después de crear un evento y antes de publicarlo
- **WHEN** se reanuda
- **THEN** el evento se publica sin crearlo de nuevo

#### Scenario: Dos corridas distintas

- **WHEN** se corre la misma carga con `--corrida c1` y después con `--corrida c2`
- **THEN** catalog tiene los eventos dos veces, cada juego con owners propios de su corrida

### Requirement: Corridas simultáneas

Dos procesos SHALL NOT usar el mismo id de corrida a la vez.

#### Scenario: Dos procesos con la misma corrida

- **WHEN** se lanza un segundo proceso con el mismo id de corrida mientras el primero sigue cargando
- **THEN** el segundo termina enseguida con un error que dice que la corrida está en uso, sin crear nada

### Requirement: Resumen de la carga

Al terminar, el cargador SHALL mostrar:

- cuántos eventos se publicaron, cuántos quedaron en borrador, cuántos fallaron y cuántos se
  saltearon;
- cuántos owners se crearon;
- la duración;
- la ruta del registro.

El código de salida MUST ser 0 si no falló ningún evento, y distinto de 0 si falló alguno.

#### Scenario: Carga completa

- **WHEN** termina una carga sin fallas de 10 eventos con 10 % de borradores
- **THEN** el resumen informa 9 publicados, 1 en borrador, 0 fallidos y 0 salteados, y el código de
  salida es 0

#### Scenario: Carga con fallas

- **WHEN** termina una carga en la que falló un evento
- **THEN** el resumen lo informa con su motivo y el código de salida es distinto de 0
