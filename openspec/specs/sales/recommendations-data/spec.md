# sales/recommendations-data Specification

## Purpose
Define los contratos internos de Sales para consultar el historial de compras confirmadas y los agregados de entradas vendidas que usa Recommendations.

## Requirements

### Requirement: Historial de compras confirmadas para recommendations
`GET /api/v1/usuarios/{usuario_id}/historial` SHALL devolver, solo con un token de servicio con
el rol `sales:recommendations_reader`, las compras confirmadas del usuario agrupadas por evento:
eventos comprados, cantidad de entradas y fecha de la última compra, incluyendo eventos pasados.
Las reservas pendientes y las compras no confirmadas SHALL NOT contar.

#### Scenario: Historial con compras confirmadas y descartes correctos
- **GIVEN** un usuario con 3 tickets VALIDO en un evento, 1 CANCELADO y una reserva sin pagar
- **WHEN** el servicio de recomendaciones consulta su historial con su token
- **THEN** responde 200 con ese evento, `tickets: 3` y la última compra, sin contar lo demás

#### Scenario: Usuario sin compras
- **WHEN** se consulta el historial de un usuario sin tickets vendidos
- **THEN** responde 200 con `compras: []`

#### Scenario: Sin el rol de servicio
- **WHEN** llega la consulta sin token, con token de usuario o con otro rol de servicio
- **THEN** responde 401 o 403 y no se ejecuta el agregado

### Requirement: Entradas vendidas por evento para popularidad
`GET /api/v1/estadisticas/eventos` SHALL devolver, solo con el rol `sales:recommendations_reader`,
la cantidad de entradas efectivamente vendidas por evento (tickets VALIDO), ordenada de mayor a
menor. Las reservas pendientes y los tickets cancelados o devueltos SHALL NOT contar.

#### Scenario: Vendidos por evento
- **GIVEN** un evento con 3 tickets VALIDO, 1 CANCELADO y una reserva pendiente sin ticket
- **WHEN** el servicio de recomendaciones consulta las estadísticas
- **THEN** el evento figura con `vendidos: 3`

#### Scenario: Sin ventas
- **WHEN** no hay tickets VALIDO en el sistema
- **THEN** responde 200 con `eventos: []`
