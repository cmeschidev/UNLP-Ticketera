## MODIFIED Requirements

### Requirement: Consulta pública y contrato
`GET /api/v1/events` (tag `events`) SHALL devolver 200 con eventos publicados sin autenticación.
Acepta `page` (>= 1, por defecto 1), `size` (1..100, por defecto 20) y filtros de búsqueda. Devuelve
`PaginaEventos` (`items`, `page`, `size`, `total`) con `EventoOut` y `SectorOut`. `owner_id` SHALL
identificar al organizador en Identity y `moneda` SHALL ser `ARS` para todos los precios.
`SectorOut.asientos_por_fila` SHALL contener el valor configurado, o `null` en sectores generales.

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
- **THEN** el cuerpo sigue la forma `{"items": [{"id": "...", "nombre": "...", "fecha_inicio": "...", "hora_inicio": "...", "lugar": "...", "direccion": null, "inicio_venta": "...", "precio_desde": "100.00", "tipo": "jazz", "imagen_hero": null, "imagen_tile": "eventos/jazz-tile.jpg", "owner_id": "...", "moneda": "ARS", "sectores": [{"id": "...", "nombre": "Platea numerada", "es_numerado": true, "capacidad": 100, "precio": "100.00", "asientos_por_fila": 10}]}], "page": 1, "size": 20, "total": 1}`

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
