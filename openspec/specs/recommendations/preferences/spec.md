# recommendations/preferences Specification

## Purpose
Define c?mo Recommendations guarda las preferencias y deduplica las vistas de usuarios autenticados.

## Requirements

### Requirement: Preferencias del usuario autenticado
`GET /api/v1/preferencias` y `PUT /api/v1/preferencias` SHALL operar siempre sobre el usuario
del access token (identity): el cuerpo nunca aporta el `usuario_id` y un token de servicio
recibe 403. El `GET` devuelve provincia, ciudad y tipos guardados; sin preferencias guardadas
devuelve `provincia: null`, `ciudad: null` y `tipos: []`. El `PUT` reemplaza la preferencia
completa (upsert), persiste los tipos como array JSONB y valida que cada tipo pertenezca a la
lista vigente de catalog.

#### Scenario: Usuario sin preferencias
- **WHEN** un usuario autenticado consulta sus preferencias sin haber guardado ninguna
- **THEN** responde 200 con zona en `null` y `tipos: []`

#### Scenario: Guardar y releer
- **WHEN** el usuario guarda provincia, ciudad y tipos
- **THEN** un `GET` posterior devuelve exactamente esos valores y los de otro usuario no cambió

#### Scenario: Tipo desconocido
- **WHEN** el `PUT` trae un tipo fuera de la lista de catalog
- **THEN** responde 422 con el campo `tipos` señalado y no guarda nada

#### Scenario: Sin identidad de usuario
- **WHEN** llega sin token o con un token de servicio
- **THEN** responde 401 o 403 y no lee ni escribe preferencias

### Requirement: Registro deduplicado de visualizaciones
`POST /api/v1/vistas` SHALL registrar que el usuario del token miró un evento, deduplicando por
(usuario, evento, minuto en UTC): las vistas repetidas dentro del mismo minuto no crean
registros nuevos. El repositorio expondrá la actividad de las últimas 24 h y purgará las vistas
vencidas según la retención configurada (30 días por defecto) al registrar una nueva.

#### Scenario: Dedup dentro del minuto
- **WHEN** el mismo usuario registra dos veces el mismo evento dentro del mismo minuto
- **THEN** ambas respuestas son 200 y existe un solo registro

#### Scenario: Otro minuto u otro usuario sí cuenta
- **WHEN** la vista es en otro minuto o de otro usuario
- **THEN** se crea un registro nuevo

#### Scenario: Purga por retención
- **GIVEN** una vista de hace más de la retención configurada
- **WHEN** se registra una vista nueva
- **THEN** la vista vencida ya no está en la tabla
