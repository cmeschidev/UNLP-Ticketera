# Spec Delta

## MODIFIED Requirements

### Requirement: Sin bucle de renovación
Si una página protegida se abre con el parámetro `auth_refreshed=1` (identity lo agrega al
volver de una renovación) y aun así no tiene un access token válido, SHALL redirigir al login
de identity con la página en `next` y `sesion=requerida`, en lugar de volver a intentar la renovación.
`sesion=requerida` indica que la página no aceptó la sesión del navegador, para que el login no la
devuelva a esa página sin volver a ingresar.

#### Scenario: La renovación no dejó un token válido
- **GIVEN** el navegador no guardó la cookie que emitió identity
- **WHEN** la página protegida se abre con `auth_refreshed=1` y sin token válido
- **THEN** se redirige al login de identity con `next` igual a la página, sin `auth_refreshed`, y con `sesion=requerida`

#### Scenario: El servicio no acepta una sesión que identity considera vigente
- **GIVEN** un access token que identity acepta y un servicio rechaza
- **WHEN** la página protegida de ese servicio se abre después de renovar
- **THEN** el navegador termina en el formulario de login de identity, sin volver solo a la página
