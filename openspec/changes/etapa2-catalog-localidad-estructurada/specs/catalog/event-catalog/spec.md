## MODIFIED Requirements

### Requirement: Búsqueda de eventos por texto y fechas
`GET /api/v1/events` SHALL aceptar los filtros opcionales `q` (texto de 1 a 100 caracteres que
coincide, sin distinguir mayúsculas, con el nombre o el lugar), `desde` y `hasta` (fechas ISO
inclusivas sobre `fecha_inicio`), `provincia` y `ciudad` (texto de hasta 100 caracteres, sin
distinguir mayúsculas, sobre los campos estructurados del evento), y `tipo` (uno de los seis
tipos vigentes), combinables entre sí y con `page` y `size`. `total` SHALL contar los publicados
que cumplen los filtros. Un texto vacío o de más de 100 caracteres, una fecha mal formada, un
`tipo` inválido o `desde` posterior a `hasta` SHALL responder 422.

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
