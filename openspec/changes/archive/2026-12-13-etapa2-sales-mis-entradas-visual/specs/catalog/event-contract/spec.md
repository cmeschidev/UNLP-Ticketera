## ADDED Requirements

### Requirement: Lugar e imágenes en la consulta individual
La respuesta de `GET /api/v1/events/{evento_id}` SHALL incluir el `lugar` del evento y las rutas
`imagen_hero` e `imagen_tile`, relativas a los assets de catalog, o `null` si el evento no tiene esa
imagen. El cambio es aditivo: los demás campos no cambian.

#### Scenario: Evento con imágenes
- **GIVEN** el evento 7 publicado en "Teatro Argentino" con `imagen_tile` `eventos/e7.webp` y sin `imagen_hero`
- **WHEN** un servicio con `catalog:reader` consulta `GET /api/v1/events/7`
- **THEN** la respuesta tiene `lugar` "Teatro Argentino", `imagen_tile` `eventos/e7.webp` e `imagen_hero` `null`
