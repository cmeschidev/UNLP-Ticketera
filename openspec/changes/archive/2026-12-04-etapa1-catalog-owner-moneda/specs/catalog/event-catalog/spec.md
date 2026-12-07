## MODIFIED Requirements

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
`GET /api/v1/events` SHALL responder 200 con los eventos publicados sin exigir autenticación
(tag `events`). SHALL aceptar `page` (>= 1, default 1), `size` (1..100, default 20) y los filtros de
búsqueda, y responder `PaginaEventos` (`items`, `page`, `size`, `total`) con `EventoOut` y
`SectorOut`. `owner_id` SHALL ser el id del organizador en identity y `moneda` SHALL ser siempre
`ARS`, la moneda de todos los precios del evento.

#### Scenario: Listado con token
- **GIVEN** un access token válido de identity para cualquier rol
- **WHEN** se consulta `GET /api/v1/events?page=1&size=2`
- **THEN** responde 200 con hasta dos eventos, `total` con la cantidad de publicados y los campos `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde`, `tipo`, `imagen_hero`, `imagen_tile`, `owner_id`, `moneda` y `sectores`

#### Scenario: Listado anónimo
- **GIVEN** un cliente sin cookie ni header de autenticación
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** responde 200 con el mismo contenido que un usuario autenticado

#### Scenario: Ejemplo de respuesta
- **GIVEN** un evento publicado de tipo `jazz` con un sector numerado y sin imagen de hero
- **WHEN** se consulta `GET /api/v1/events?page=1&size=20`
- **THEN** el cuerpo sigue la forma `{"items": [{"id": "...", "nombre": "...", "fecha_inicio": "...", "hora_inicio": "...", "lugar": "...", "direccion": null, "inicio_venta": "...", "precio_desde": "100.00", "tipo": "jazz", "imagen_hero": null, "imagen_tile": "eventos/jazz-tile.jpg", "owner_id": "...", "moneda": "ARS", "sectores": [{"id": "...", "nombre": "Platea numerada", "es_numerado": true, "capacidad": 100, "precio": "100.00"}]}], "page": 1, "size": 20, "total": 1}`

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
