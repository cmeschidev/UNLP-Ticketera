## MODIFIED Requirements

### Requirement: Destinatario resuelto en identity
Para los envíos generados por eventos, el servicio SHALL obtener el email vigente del `user_id` con
`GET /api/v1/users/{user_id}/contact` de identity, autenticado con su token de servicio (cliente
`notifications`), al momento de enviar. Ese email MUST NOT guardarse en el registro del envío más allá
del intento. Los envíos directos usan el email o el teléfono que trae el pedido, sin consultar a
identity.

#### Scenario: Usuario provisional
- **GIVEN** una notificación pendiente para un usuario provisional de identity
- **WHEN** se entrega
- **THEN** el servicio obtiene su email de identity y el mail se envía a esa dirección

#### Scenario: Email cambiado
- **GIVEN** un usuario que cambió su email después del evento
- **WHEN** se entrega la notificación
- **THEN** se usa el email vigente que devuelve identity

#### Scenario: Usuario inexistente
- **WHEN** identity responde 404 para el `user_id`
- **THEN** la notificación queda `fallida` con el motivo `destinatario_inexistente`, sin reintentos

#### Scenario: Envío directo sin consultar a identity
- **GIVEN** identity detenido
- **WHEN** se entrega un envío directo con el email en el pedido
- **THEN** el mail se envía a ese email sin llamar a identity

#### Scenario: Ruta de contacto de identity
- **WHEN** se entrega una notificación generada por un evento para un `user_id`
- **THEN** el servicio pide `GET /api/v1/users/{user_id}/contact` a identity con su token de servicio y usa el `email` de la respuesta

## ADDED Requirements

### Requirement: Contactos de los admins en identity
Para los avisos a los admins, el servicio SHALL obtener la lista con
`GET /api/v1/users/contacts?role=admin` de identity, con su token de servicio y con el mismo timeout,
reintentos y circuit breaker que el contacto individual. Una respuesta que no es una lista de
contactos con email SHALL tratarse como falla transitoria.

#### Scenario: Lista de admins
- **GIVEN** identity con dos admins activos
- **WHEN** el servicio pide los contactos de los admins
- **THEN** recibe los dos `user_id` con su email y su nombre

#### Scenario: Identity no responde
- **GIVEN** identity no responde
- **WHEN** el servicio pide los contactos de los admins
- **THEN** reintenta y, si sigue fallando, informa una falla transitoria sin registrar avisos

#### Scenario: Respuesta inválida
- **WHEN** identity responde 200 con un cuerpo que no es una lista
- **THEN** se trata como falla transitoria
