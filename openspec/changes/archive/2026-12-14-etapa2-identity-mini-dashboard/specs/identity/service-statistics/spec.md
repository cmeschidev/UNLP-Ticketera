## ADDED Requirements

### Requirement: Página de estado de identity

La interfaz de identity SHALL tener la página `/admin/estado` para `admin` e `identity:admin`, con la salud, las dependencias y los indicadores de identity calculados al abrirla, con el mismo formato que el dashboard central, la hora del cálculo y un botón "Refrescar". `/admin/usuarios` MUST tener un link a ella.

#### Scenario: Administrador de identity

- **GIVEN** un usuario con `identity:admin` y sesión iniciada
- **WHEN** abre `/admin/estado`
- **THEN** ve la salud `ok`, `postgres` y `redis` en `ok`, los usuarios activos e inactivos, la tabla por rol, las solicitudes pendientes y los eventos sin publicar

#### Scenario: Refrescar

- **GIVEN** la página abierta y una cuenta nueva registrada después
- **WHEN** aprieta "Refrescar"
- **THEN** `usuarios_activos` suma uno y la hora del cálculo cambia

#### Scenario: Sin permiso

- **GIVEN** un usuario con `customer` o con `event_owner`
- **WHEN** abre `/admin/estado`
- **THEN** ve "No tenés permiso para ver esta página." y ningún indicador

#### Scenario: Sin sesión

- **GIVEN** un visitante sin sesión
- **WHEN** abre `/admin/estado`
- **THEN** se lo lleva al login con `next` hacia `/admin/estado`

#### Scenario: Redis caído

- **GIVEN** la base responde y Redis no, con una sesión ya validada
- **WHEN** el administrador aprieta "Refrescar"
- **THEN** ve la salud `degradado`, `redis` en `caido` y los indicadores

#### Scenario: Link desde Usuarios

- **GIVEN** un administrador en `/admin/usuarios`
- **WHEN** sigue el link "Estado del servicio"
- **THEN** llega a `/admin/estado`
