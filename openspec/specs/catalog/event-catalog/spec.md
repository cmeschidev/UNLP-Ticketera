# event-catalog Specification

## Purpose

Define el evento publicado del catálogo de `catalog` y su consulta pública: qué información ve un
cliente, cómo se ordena y pagina, cómo se comportan la API y la página con datos, sin datos o con
fallos de la base, y qué garantías mínimas de seguridad ofrece.

## Requirements

### Requirement: Evento publicado en el catálogo
El catálogo SHALL mostrar solo eventos publicados, con nombre, fecha y hora de inicio, lugar,
inicio de venta, tipo, imágenes y los sectores con su tipo y precio. Los eventos demo SHALL estar
disponibles desde el primer arranque con identificadores estables, tipo e imágenes, y SHALL NOT
duplicarse al reiniciar. Su owner SHALL ser el organizador demo de identity
(`00000000-0000-4000-8000-000000000101`).

#### Scenario: Eventos demo disponibles
- **GIVEN** un sistema recién levantado, sin datos previos en el schema `catalog`
- **WHEN** se consulta el catálogo
- **THEN** se muestran los nueve eventos demo publicados con su fecha, hora, lugar, tipo, imágenes y los precios de sus sectores, con al menos uno de cada tipo

#### Scenario: Owner de los eventos demo
- **GIVEN** un sistema recién levantado
- **WHEN** se consulta el catálogo
- **THEN** los nueve eventos demo tienen `owner_id` `00000000-0000-4000-8000-000000000101`, el id de `owner@ticketera.local` en identity

#### Scenario: Evento demo que cambió de owner
- **GIVEN** una base donde un evento demo ya no tiene su owner inventado original
- **WHEN** se aplica la migración del owner demo
- **THEN** ese evento conserva su owner

#### Scenario: Reinicio del sistema
- **GIVEN** el sistema ya se levantó una vez
- **WHEN** se reinicia el contenedor `catalog`
- **THEN** los eventos demo siguen teniendo los mismos ids, tipos e imágenes, y no aparecen duplicados

#### Scenario: Evento no publicado
- **GIVEN** un evento en el schema `catalog` con `publicado = false`
- **WHEN** se consulta el catálogo
- **THEN** ese evento no aparece en la lista ni se cuenta en `total`

### Requirement: Consulta pública y contrato
`GET /api/v1/events` (tag `events`) SHALL devolver 200 con eventos publicados sin autenticación.
Acepta `page` (>= 1, por defecto 1), `size` (1..100, por defecto 20) y filtros de búsqueda. Devuelve
`PaginaEventos` (`items`, `page`, `size`, `total`) con `EventoOut` y `SectorOut`. `owner_id` SHALL
identificar al organizador en Identity y `moneda` SHALL ser `ARS` para todos los precios.
`SectorOut.asientos_por_fila` SHALL contener el valor configurado, o `null` en sectores generales.

#### Scenario: Listado con token
- **GIVEN** un access token válido de identity para cualquier rol
- **WHEN** se consulta `GET /api/v1/events?page=1&size=2`
- **THEN** responde 200 con hasta dos eventos, `total` con la cantidad de publicados y los campos `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `fecha_fin`, `hora_fin`, `lugar`, `direccion`, `inicio_venta`, `precio_desde`, `tipo`, `imagen_hero`, `imagen_tile`, `owner_id`, `moneda` y `sectores`

#### Scenario: Listado anónimo
- **GIVEN** un cliente sin cookie ni header de autenticación
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** responde 200 con el mismo contenido que un usuario autenticado

#### Scenario: Ejemplo de respuesta
- **GIVEN** un evento publicado de tipo `jazz` con un sector numerado y sin imagen de hero
- **WHEN** se consulta `GET /api/v1/events?page=1&size=20`
- **THEN** el cuerpo sigue la forma `{"items": [{"id": "...", "nombre": "...", "fecha_inicio": "...", "hora_inicio": "...", "fecha_fin": "...", "hora_fin": "...", "lugar": "...", "direccion": null, "inicio_venta": "...", "precio_desde": "100.00", "tipo": "jazz", "imagen_hero": null, "imagen_tile": "eventos/jazz-tile.jpg", "owner_id": "...", "moneda": "ARS", "sectores": [{"id": "...", "nombre": "Platea numerada", "es_numerado": true, "capacidad": 100, "precio": "100.00", "asientos_por_fila": 10}]}], "page": 1, "size": 20, "total": 1}`; `fecha_fin` y `hora_fin` pueden ser `null`

#### Scenario: Consultas simultáneas
- **GIVEN** el catálogo con eventos publicados
- **WHEN** llegan varias consultas al mismo tiempo con los mismos parámetros
- **THEN** todas responden 200 con la misma lista y no se modifica ningún dato

#### Scenario: Reintento idéntico
- **GIVEN** una respuesta 200 de `GET /api/v1/events?page=1&size=20`
- **WHEN** se repite exactamente la misma consulta
- **THEN** se obtiene el mismo `items`, `page`, `size` y `total`, sin efectos secundarios

#### Scenario: Evento anterior a los campos nuevos
- **GIVEN** un evento publicado antes de este change, sin tipo ni imágenes
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** aparece con `tipo`, `imagen_hero` e `imagen_tile` en `null` y el resto de sus campos sin cambios

#### Scenario: Owner y moneda para otros servicios
- **GIVEN** un evento publicado por un usuario `event_owner`
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** el evento trae `owner_id` igual al `sub` de ese usuario y `moneda` `ARS`, y no trae `descripcion` ni `publicado`

### Requirement: Validación y errores de API
`GET /api/v1/events` SHALL responder 422 con parámetros fuera de rango, 503 ante indisponibilidad
identificable de PostgreSQL y 500 ante fallos inesperados. Con identity no disponible y sin claves,
un request anónimo SHALL responder 200 y uno con token SHALL responder 503 del middleware; con
claves en caché, un token válido SHALL responder 200; un token inválido o vencido SHALL responder
401. Los errores SHALL documentarse en OpenAPI bajo el tag `events`.

#### Scenario: Parámetros inválidos
- **WHEN** se consulta con `page=0`, `size=101`, `size=abc` o `page=1; DROP TABLE evento`
- **THEN** responde 422 con el detalle del parámetro inválido y el schema `catalog` queda intacto

#### Scenario: identity no disponible, cliente anónimo
- **GIVEN** identity no responde y no hay claves en caché
- **WHEN** se consulta el catálogo sin token
- **THEN** responde 200, porque sin token el middleware no intenta validar ni consultar claves

#### Scenario: identity no disponible, cliente con token
- **GIVEN** identity no responde y no hay claves en caché
- **WHEN** se consulta el catálogo con un token
- **THEN** responde 503 del middleware global, sin ejecutar el endpoint

#### Scenario: Claves de identity en caché
- **GIVEN** identity no responde pero el proceso ya tiene una clave en caché
- **WHEN** se consulta el catálogo con un token válido firmado con esa clave
- **THEN** responde 200

#### Scenario: Token inválido o vencido
- **GIVEN** un token vencido, inválido o con formato distinto de `Bearer <token>`
- **WHEN** se consulta el catálogo
- **THEN** responde 401 del middleware global, sin ejecutar el endpoint

#### Scenario: Base no disponible
- **GIVEN** PostgreSQL no responde o la conexión falla de forma identificable
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** responde 503 con un detalle genérico, el `request_id` en la respuesta y una entrada de bitácora con nivel `error`

#### Scenario: Fallo inesperado
- **GIVEN** la consulta falla por un error no reconocido como indisponibilidad
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** responde 500 con un detalle genérico, sin SQL, DSN, credenciales ni stack trace

### Requirement: Orden y paginación estables
El listado SHALL ordenarse por fecha de inicio ascendente y, para eventos con la misma fecha, por
id ascendente. `total` SHALL contar todos los eventos publicados, no solo los de la página. Una
página vacía SHALL responder 200 con `items: []` y el `total` correspondiente.

#### Scenario: Segunda página
- **GIVEN** más eventos publicados que el tamaño de página
- **WHEN** se consulta `page=2&size=2`
- **THEN** se reciben los dos eventos siguientes en el orden por fecha e id, y `total` sigue siendo el total general

#### Scenario: Página vacía
- **GIVEN** tres eventos publicados
- **WHEN** se consulta `page=4&size=2`
- **THEN** responde 200 con `items: []` y `total: 3`

#### Scenario: Misma fecha de inicio
- **GIVEN** dos eventos con la misma fecha de inicio
- **WHEN** se consulta el catálogo
- **THEN** aparecen ordenados por id ascendente en todas las páginas

### Requirement: Seguridad de la consulta y de los errores
La consulta SHALL usar parámetros enlazados para todo dato que provenga del cliente y SHALL NOT
interpolar texto del request en SQL. El filtro de publicados SHALL aplicarse en la consulta, no solo
en la capa de presentación. Las respuestas de error SHALL exponer solo un mensaje genérico y el
`request_id`, y SHALL NOT incluir SQL, DSN, credenciales, tokens, rutas internas ni stack traces.

#### Scenario: Intento de inyección en parámetros
- **GIVEN** un evento publicado
- **WHEN** se envía `size=1; DELETE FROM evento` o un valor con comillas y comentarios SQL
- **THEN** la petición es rechazada con 422 por la validación de tipo, la tabla `evento` conserva sus filas y la respuesta no contiene SQL

#### Scenario: Intento de inyección indirecta
- **GIVEN** un repositorio con acceso a PostgreSQL real
- **WHEN** se invoca el listado con valores de página y tamaño válidos pero con contenido sospechoso en otros parámetros
- **THEN** la consulta se ejecuta con parámetros enlazados y devuelve solo eventos publicados

#### Scenario: Evento privado no filtrado en la interfaz
- **GIVEN** un evento no publicado con un nombre llamativo
- **WHEN** se consulta la API y se abre la página
- **THEN** el evento no aparece en ninguna de las dos

#### Scenario: Error sin filtración
- **GIVEN** una excepción que contiene el DSN, una sentencia SQL y una credencial en su mensaje
- **WHEN** el cliente recibe la respuesta de error
- **THEN** el cuerpo contiene solo el mensaje genérico y no expone ninguno de esos valores; la bitácora registra el tipo de error y el `request_id`, nunca la credencial

### Requirement: Página pública del catálogo
La página `/events` SHALL ser la landing pública del catálogo: sin exigir sesión ni redirigir a
identity, con el título "Eventos", las secciones de la landing, textos visibles en español, un estado
vacío y un aviso cuando la consulta falla. SHALL usar el logo, el favicon y los estilos compartidos,
sin la ilustración de fondo de las demás páginas. El idioma de los textos SHALL NOT alterar la ruta
`/events`, los campos JSON ni los identificadores técnicos.

#### Scenario: Cliente sin sesión
- **GIVEN** un navegador sin cookie `access_token`
- **WHEN** se abre `http://localhost:3002/events`
- **THEN** la página muestra la landing con el encabezado de visitante y no redirige a identity

#### Scenario: Etiquetas visibles en español
- **GIVEN** la página `/events` con eventos publicados
- **WHEN** se abre la página
- **THEN** se muestran el título "Eventos" (visible o para lectores de pantalla), "Este fin de semana", "Esta semana", "Próximos eventos", "Ver más eventos" y "Buscar", sin cambiar la ruta ni los campos del contrato

#### Scenario: Sin eventos publicados
- **GIVEN** no hay próximos eventos publicados
- **WHEN** se abre la página
- **THEN** se muestra el hero de marca y un estado vacío, sin tarjetas ni error

#### Scenario: Fallo al consultar
- **GIVEN** la consulta al catálogo falla
- **WHEN** se abre la página
- **THEN** se muestra un aviso de que el catálogo no está disponible, sin redirigir

#### Scenario: Assets compartidos
- **WHEN** se abre la página `/events`
- **THEN** se cargan el logo, la hoja de estilos y las imágenes de respaldo de `/shared/...`, y la página no tiene la ilustración de boletos de fondo

### Requirement: Encabezado y representación segura
El encabezado de `/events` SHALL tener el logo con link a la entrada única (`platform/navigation`), el
buscador (texto, desde y hasta), "Mis reservas" para un `customer` con reservas pendientes y, al
final, el menú de usuario compartido (`platform/user-menu`). MUST NOT mostrar links de sesión
propios, "Inicio", "Configuración" ni "Mis entradas", ni consultar entradas a sales. Los datos del
evento SHALL renderizarse como texto escapado.

#### Scenario: Encabezado con sesión válida
- **GIVEN** un navegador con un access token válido
- **WHEN** se abre la página
- **THEN** el encabezado muestra el menú de usuario con sesión, sin "Mi cuenta", "Cerrar sesión", "Inicio", "Configuración" ni "Mis entradas" fuera del menú

#### Scenario: Encabezado de un cliente con reservas pendientes
- **GIVEN** un `customer` con una reserva pendiente
- **WHEN** se abre la página
- **THEN** el encabezado muestra "Mis reservas"

#### Scenario: Encabezado de un visitante
- **GIVEN** un navegador sin sesión
- **WHEN** se abre la página
- **THEN** el encabezado muestra el buscador y el ícono que lleva al login, sin "Ingresar" ni "Registrarse" propios

#### Scenario: Sales no disponible
- **GIVEN** sales detenido y un `customer` con sesión
- **WHEN** se abre la página
- **THEN** se muestra el catálogo con el encabezado, sin "Mis reservas"

#### Scenario: Contenido hostil en un evento
- **GIVEN** un evento publicado cuyo `nombre` contiene `<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** el texto aparece escapado como contenido visible, en la tarjeta y en el hero, no hay elemento `script` inyectado y no se ejecuta código

#### Scenario: Buscar desde el encabezado
- **GIVEN** la landing abierta
- **WHEN** se escribe "jazz" en el buscador, se elige un rango de fechas y se envía
- **THEN** la página pasa a `/events?q=jazz&desde=...&hasta=...` y muestra los resultados; la URL se puede compartir y recargar

#### Scenario: Texto hostil en la búsqueda
- **GIVEN** `/events?q=<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** el texto aparece escapado en el buscador y en el mensaje sin resultados, y no se ejecuta código

### Requirement: Búsqueda de eventos por texto y fechas
`GET /api/v1/events` SHALL combinar `q` (1–100 caracteres en nombre o lugar), `desde` y
`hasta` (fechas ISO inclusivas de `fecha_inicio`), `provincia` y `ciudad` (campos
estructurados, hasta 100 caracteres), y `tipo` (uno de los seis vigentes), con `page` y
`size`. Los filtros de texto no distinguen mayúsculas. `total` SHALL contar los publicados
que coincidan. Parámetros inválidos, incluida una fecha `desde` posterior a `hasta`,
SHALL responder 422.

#### Scenario: Texto en el nombre o en el lugar
- **GIVEN** un evento publicado "Jazz bajo las estrellas" y otro en el "Teatro Coliseo"
- **WHEN** se consulta `GET /api/v1/events?q=JAZZ` y después `?q=coliseo`
- **THEN** la primera respuesta incluye el evento de jazz, la segunda el del Teatro Coliseo, y `total` cuenta solo los que coinciden

#### Scenario: Rango de fechas inclusivo
- **GIVEN** eventos publicados el 5, el 6 y el 10 de diciembre
- **WHEN** se consulta `?desde=2026-12-05&hasta=2026-12-06`
- **THEN** responde 200 con los eventos del 5 y del 6, ordenados por fecha e id

#### Scenario: Filtros combinados con la paginación
- **GIVEN** tres eventos publicados de jazz desde el 1 de diciembre
- **WHEN** se consulta `?q=jazz&desde=2026-12-01&page=2&size=2`
- **THEN** responde 200 con el tercero y `total: 3`

#### Scenario: Filtro por provincia, ciudad y tipo
- **GIVEN** un evento publicado folk en Rosario, Santa Fe, y otro de rock en Córdoba
- **WHEN** se consulta `?provincia= santa fe &tipo=folk` y después `?ciudad=ROSARIO`
- **THEN** la primera respuesta incluye solo el evento de Rosario, y la segunda también, con `total: 1` en ambas

#### Scenario: Sin resultados
- **WHEN** se consulta con un `q` que no coincide con ningún evento publicado
- **THEN** responde 200 con `items: []` y `total: 0`

#### Scenario: Filtros inválidos
- **WHEN** se consulta con `q=` vacío, un `q` de 101 caracteres, `desde=2026-13-01`, `desde=2026-12-10&hasta=2026-12-05` o `tipo=sinfonia`
- **THEN** responde 422 con el detalle del parámetro y no se ejecuta la consulta

#### Scenario: Texto con caracteres de SQL
- **GIVEN** eventos publicados
- **WHEN** se consulta con `q=' OR 1=1 --` o con `q=%`
- **THEN** responde 200 tratando el texto como literal, sin devolver eventos que no lo contienen, y la tabla `evento` queda intacta

#### Scenario: Búsqueda repetida
- **GIVEN** una respuesta 200 a una búsqueda con `q`, `desde` y `hasta`
- **WHEN** se repite la misma consulta, o llegan varias iguales al mismo tiempo
- **THEN** todas responden lo mismo y no se modifica ningún dato

#### Scenario: Evento no publicado que coincide
- **GIVEN** un borrador cuyo nombre coincide con `q`
- **WHEN** se busca ese texto
- **THEN** el borrador no aparece ni se cuenta en `total`

### Requirement: Tipo e imágenes del evento
Un evento SHALL poder tener un `tipo` de la lista fija concierto, jazz, teatro, electrónica, folk o
danza, o ninguno, y dos rutas de imagen opcionales: `imagen_hero`, horizontal, e `imagen_tile`,
póster 4:5. Cada ruta SHALL ser relativa a los assets de catalog, y el dominio SHALL rechazar URLs,
rutas absolutas y rutas con `..`. La interfaz SHALL usar imágenes de respaldo de los assets
compartidos cuando falta una imagen, y SHALL NOT cargar imágenes externas.

#### Scenario: Ruta válida
- **WHEN** un evento se construye con `imagen_tile` igual a `eventos/jazz-tile.jpg`
- **THEN** se acepta y la API devuelve esa ruta

#### Scenario: Ruta inválida
- **WHEN** un evento se construye con `https://ejemplo.com/a.jpg`, `/etc/passwd` o `eventos/../secreto.jpg` como ruta de imagen
- **THEN** el dominio lo rechaza con `DatoInvalido` sobre el campo de la imagen

#### Scenario: Tipo fuera de la lista
- **WHEN** un evento se construye con `tipo` igual a `cumbia`
- **THEN** el dominio lo rechaza con `DatoInvalido` sobre `tipo`

#### Scenario: Evento sin imágenes
- **GIVEN** un evento publicado sin `imagen_hero` ni `imagen_tile`
- **WHEN** se abre `/events`
- **THEN** su tarjeta muestra el póster genérico de los assets compartidos y el evento no entra en el hero

#### Scenario: Imágenes de demo con licencia registrada
- **WHEN** se revisan las imágenes de los eventos demo en los assets de catalog
- **THEN** cada una figura en el README de esos assets con su autor, licencia (dominio público o CC BY) y origen

### Requirement: Secciones de la landing
`/events` SHALL mostrar, sin búsqueda activa, un hero con hasta cinco próximos eventos publicados
que tienen `imagen_hero`, con nombre, fecha y acceso al evento, o la imagen de marca si no hay
ninguno; "Este fin de semana" (sábado y domingo de la semana en curso, o los próximos) y "Esta
semana" (de hoy al domingo), omitidas si están vacías; y "Próximos eventos" desde hoy, por fecha, con
"Ver más eventos" mientras queden páginas.

#### Scenario: Hero con imágenes
- **GIVEN** siete próximos eventos publicados, seis con `imagen_hero`
- **WHEN** se abre `/events`
- **THEN** el hero muestra los cinco primeros por fecha que tienen imagen, cada uno con su nombre, su fecha y un link al evento en sales

#### Scenario: Hero sin imágenes
- **GIVEN** ningún próximo evento tiene `imagen_hero`
- **WHEN** se abre `/events`
- **THEN** el hero muestra la imagen de marca, sin eventos

#### Scenario: Filas por fecha
- **GIVEN** un reloj fijo el jueves 3 de diciembre de 2026 y eventos el sábado 5 y el jueves 10
- **WHEN** se abre `/events`
- **THEN** "Este fin de semana" y "Esta semana" muestran el del 5, y el del 10 aparece solo en "Próximos eventos"

#### Scenario: Domingo
- **GIVEN** un reloj fijo un domingo
- **WHEN** se abre `/events`
- **THEN** "Este fin de semana" es ese domingo y "Esta semana" es solo ese día

#### Scenario: Fila vacía
- **GIVEN** ningún evento publicado este fin de semana
- **WHEN** se abre `/events`
- **THEN** no aparece la fila "Este fin de semana"

#### Scenario: Eventos pasados
- **GIVEN** un evento publicado con fecha anterior a hoy
- **WHEN** se abre `/events` sin búsqueda
- **THEN** no aparece en el hero, en las filas ni en "Próximos eventos"

#### Scenario: Ver más eventos
- **GIVEN** más próximos eventos que el tamaño de página
- **WHEN** se presiona "Ver más eventos"
- **THEN** se agregan los de la página siguiente debajo de los ya mostrados, y el botón desaparece al llegar al último

#### Scenario: Búsqueda activa
- **GIVEN** `/events?q=jazz`
- **WHEN** se abre la página
- **THEN** se muestran solo los resultados en la grilla, sin hero ni filas, con el texto buscado en el buscador

#### Scenario: Búsqueda sin resultados
- **GIVEN** una búsqueda sin coincidencias
- **WHEN** se abre la página
- **THEN** se muestra un mensaje de que no hay eventos que coincidan con la búsqueda y un link para ver todos

#### Scenario: Búsqueda inválida
- **GIVEN** `/events?desde=2026-12-10&hasta=2026-12-05`
- **WHEN** se abre la página
- **THEN** se muestra un aviso de que el rango de fechas no es válido, sin error de servidor

### Requirement: Tarjeta de evento con el color de su tipo
Cada evento SHALL mostrarse como un boleto: el póster 4:5 arriba y, tras una línea perforada, un
talón sin foto con el lugar, el nombre, el día y el mes y año destacados, la hora, el precio desde y
la etiqueta del tipo, sobre el color de ese tipo. Sin tipo, el talón SHALL usar el color de la marca
sin etiqueta. Cada color SHALL tener contraste de 10:1 o más con el texto principal y 7:1 con el
secundario. La tarjeta SHALL ser un link al evento en sales.

#### Scenario: Talón por tipo
- **GIVEN** un evento publicado de tipo `jazz`
- **WHEN** se muestra su tarjeta
- **THEN** el talón usa el color de jazz y muestra la etiqueta "Jazz" con el lugar, el nombre, la fecha, la hora y el precio desde

#### Scenario: Evento sin tipo
- **GIVEN** un evento publicado sin `tipo`
- **WHEN** se muestra su tarjeta
- **THEN** el talón usa el color de la marca y no muestra etiqueta de tipo

#### Scenario: Evento sin sectores
- **GIVEN** un evento publicado sin sectores
- **WHEN** se muestra su tarjeta
- **THEN** el talón muestra "Sin precio" en lugar del precio desde

#### Scenario: Acceso con teclado
- **WHEN** se recorre la página con Tab
- **THEN** cada tarjeta recibe el foco con un indicador visible y Enter abre el evento en sales

#### Scenario: Pantalla chica
- **GIVEN** un ancho de 360 px
- **WHEN** se abre `/events`
- **THEN** las filas se desplazan en horizontal, la grilla pasa a una o dos columnas y no hay desplazamiento horizontal de la página
