## ADDED Requirements

### Requirement: Lugar e imágenes del evento
Al sincronizar un evento, sales SHALL guardar su lugar y las rutas de sus imágenes (`imagen_hero` e
`imagen_tile`) tal como las informa catalog, o nulas si no las tiene. Son datos descriptivos: SHALL
actualizarse como el nombre o las fechas y MUST NOT considerarse un cambio comercial. Una ruta que
no cumple el formato de catalog SHALL guardarse como nula, con un aviso en el log, sin rechazar el
evento.

#### Scenario: Evento con lugar e imágenes
- **GIVEN** catalog publica el evento `e-1` en "Teatro Argentino" con `imagen_tile` `eventos/e1.webp`
- **WHEN** sales lo sincroniza
- **THEN** guarda ese lugar y esa ruta, y el resultado es `creado`

#### Scenario: Lugar cambiado
- **GIVEN** `e-1` sincronizado en "Teatro Argentino"
- **WHEN** catalog informa "Sala Ópera" y se sincroniza
- **THEN** el resultado es `actualizado`, el lugar es "Sala Ópera" y el inventario no cambia

#### Scenario: Catalog sin los campos
- **GIVEN** una consulta individual de catalog que no trae `lugar` ni las imágenes
- **WHEN** sales sincroniza el evento por la notificación
- **THEN** la sincronización se completa y el lugar y las imágenes quedan como estaban

#### Scenario: Ruta inválida
- **WHEN** catalog informa `imagen_hero` `https://otro.sitio/x.png`
- **THEN** sales guarda `imagen_hero` nula, registra un aviso y sincroniza el resto del evento
