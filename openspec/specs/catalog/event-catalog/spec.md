# event-catalog Specification

## Purpose

Define el evento publicado del catálogo de `catalog` y su consulta pública: qué información ve un
cliente, cómo se ordena y pagina, cómo se comportan la API y la página con datos, sin datos o con
fallos de la base, y qué garantías mínimas de seguridad ofrece.

## Requirements

### Requirement: Evento publicado en el catálogo
El catálogo SHALL mostrar solo eventos publicados, con nombre, fecha y hora de inicio, lugar,
inicio de venta y los sectores con su tipo y precio. Los eventos demo SHALL estar disponibles desde
el primer arranque con identificadores estables y SHALL NOT duplicarse al reiniciar.

#### Scenario: Eventos demo disponibles
- **GIVEN** un sistema recién levantado, sin datos previos en el schema `catalog`
- **WHEN** se consulta el catálogo
- **THEN** se muestran los eventos demo publicados con su fecha, hora, lugar y los precios de sus sectores

#### Scenario: Reinicio del sistema
- **GIVEN** el sistema ya se levantó una vez
- **WHEN** se reinicia el contenedor `catalog`
- **THEN** los eventos demo siguen teniendo los mismos ids y no aparecen duplicados

#### Scenario: Evento no publicado
- **GIVEN** un evento en el schema `catalog` con `publicado = false`
- **WHEN** se consulta el catálogo
- **THEN** ese evento no aparece en la lista ni se cuenta en `total`

### Requirement: Consulta pública y contrato
`GET /api/v1/events` SHALL responder 200 con los eventos publicados sin exigir autenticación
(tag `events`). SHALL aceptar `page` (entero >= 1, default 1) y `size` (entero 1..100, default 20).
La respuesta SHALL ser `PaginaEventos` (`items`, `page`, `size`, `total`), con elementos `EventoOut`
(`id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde`,
`sectores`) y `SectorOut` (`id`, `nombre`, `es_numerado`, `capacidad`, `precio`).

#### Scenario: Listado con token
- **GIVEN** un access token válido de identity para cualquier rol
- **WHEN** se consulta `GET /api/v1/events?page=1&size=2`
- **THEN** responde 200 con hasta dos eventos, `total` con la cantidad de publicados y los campos `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde` y `sectores`

#### Scenario: Listado anónimo
- **GIVEN** un cliente sin cookie ni header de autenticación
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** responde 200 con el mismo contenido que un usuario autenticado

#### Scenario: Ejemplo de respuesta
- **GIVEN** un evento publicado con un sector numerado
- **WHEN** se consulta `GET /api/v1/events?page=1&size=20`
- **THEN** el cuerpo sigue la forma `{"items": [{"id": "...", "nombre": "...", "fecha_inicio": "...", "hora_inicio": "...", "lugar": "...", "direccion": null, "inicio_venta": "...", "precio_desde": "100.00", "sectores": [{"id": "...", "nombre": "Platea numerada", "es_numerado": true, "capacidad": 100, "precio": "100.00"}]}], "page": 1, "size": 20, "total": 1}`, con todos los nombres de campo alineados con `UsuarioOut`/`PaginaUsuarios`

#### Scenario: Consultas simultáneas
- **GIVEN** el catálogo con eventos publicados
- **WHEN** llegan varias consultas al mismo tiempo con los mismos parámetros
- **THEN** todas responden 200 con la misma lista y no se modifica ningún dato

#### Scenario: Reintento idéntico
- **GIVEN** una respuesta 200 de `GET /api/v1/events?page=1&size=20`
- **WHEN** se repite exactamente la misma consulta
- **THEN** se obtiene el mismo `items`, `page`, `size` y `total`, sin efectos secundarios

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
La página `/events` SHALL mostrar los eventos publicados sin exigir sesión ni redirigir a identity,
con el título "Eventos", etiquetas visibles en español ("Fecha", "Hora", "Lugar", "Precio"), una
tarjeta por evento, un estado vacío y un aviso cuando la consulta falla. SHALL usar el logo, el
favicon y los estilos compartidos. El idioma de estos textos SHALL NOT alterar la ruta `/events`,
los campos JSON ni los identificadores técnicos.

#### Scenario: Cliente sin sesión
- **GIVEN** un navegador sin cookie `access_token`
- **WHEN** se abre `http://localhost:3002/events`
- **THEN** la página muestra el catálogo con el encabezado de visitante y no redirige a identity

#### Scenario: Etiquetas visibles en español
- **GIVEN** la página `/events` con eventos publicados
- **WHEN** se abre la página
- **THEN** se muestran el título "Eventos" y las etiquetas "Fecha", "Hora", "Lugar" y "Precio", sin cambiar la ruta ni los campos del contrato

#### Scenario: Sin eventos publicados
- **GIVEN** no hay eventos publicados
- **WHEN** se abre la página
- **THEN** se muestra un estado vacío, sin tarjetas ni error

#### Scenario: Fallo al consultar
- **GIVEN** la consulta al catálogo falla
- **WHEN** se abre la página
- **THEN** se muestra un aviso de que el catálogo no está disponible, sin redirigir

#### Scenario: Assets compartidos
- **WHEN** se abre la página `/events`
- **THEN** se cargan el logo y la hoja de estilos de `/shared/...`

### Requirement: Encabezado y representación segura
El encabezado de `/events` SHALL tener el logo con link a la entrada única (`platform/navigation`), "Mis
reservas" para un `customer` con reservas pendientes y, al final, el menú de usuario compartido
(`platform/user-menu`). MUST NOT mostrar links ni botones de sesión propios, "Inicio", "Configuración"
ni "Mis entradas", ni consultar las entradas del usuario a sales. Los datos del evento SHALL renderizarse
como texto escapado, sin interpretar HTML ni scripts.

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
- **THEN** el encabezado muestra el ícono que lleva al login, sin "Ingresar" ni "Registrarse" propios

#### Scenario: Sales no disponible
- **GIVEN** sales detenido y un `customer` con sesión
- **WHEN** se abre la página
- **THEN** se muestra el catálogo con el encabezado, sin "Mis reservas"

#### Scenario: Contenido hostil en un evento
- **GIVEN** un evento publicado cuyo `nombre` contiene `<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** el texto aparece escapado como contenido visible, no hay elemento `script` inyectado y no se ejecuta código
