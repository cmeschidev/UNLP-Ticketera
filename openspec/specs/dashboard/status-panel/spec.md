# dashboard/status-panel Specification

## Purpose
Define el panel central del administrador de tiketeAR: reúne en una sola vista la salud, las
dependencias y las estadísticas de cada servicio consultándolos por HTTP, sin leer sus bases ni
conocer sus dominios, y sigue mostrándose aunque alguno no responda.

## Requirements

### Requirement: Panel de todos los servicios

`GET /api/v1/panel` SHALL devolver, para cada servicio configurado, su salud y dependencias según su `/health/ready` y sus indicadores según su `GET /api/v1/estadisticas`, pedido con el token de servicio del dashboard. Además SHALL incluir el estado del mail según el `/readyz` de Mailpit, y el momento en que se obtuvo cada dato.

#### Scenario: Todos responden

- **GIVEN** cinco servicios configurados que responden su salud y sus estadísticas
- **WHEN** un admin pide `GET /api/v1/panel`
- **THEN** recibe 200 con los cinco servicios disponibles, sus dependencias, sus indicadores, el estado del mail y el momento de cada dato

#### Scenario: Servicio que todavía no publica estadísticas

- **GIVEN** un servicio cuyo `/health/ready` responde 200 y cuyo `/api/v1/estadisticas` responde 404
- **WHEN** se arma el panel
- **THEN** el servicio aparece con su salud y dependencias, y sus indicadores con el aviso "todavía no publica estadísticas"

### Requirement: Servicios no disponibles

El dashboard SHALL consultar a todos los servicios en paralelo con un timeout por servicio (6 s por defecto). El token de servicio MUST pedirse antes, con su propio plazo (10 s por defecto), que no se descuenta del de cada servicio. Un servicio que no responde, responde con error o devuelve un formato inválido MUST aparecer como no disponible con el motivo (`timeout`, `error HTTP <código>`, `formato inválido` o `sin token de servicio`) sin afectar a los demás.

#### Scenario: Un servicio lento

- **GIVEN** catalog tarda 10 s en responder y los demás responden enseguida
- **WHEN** se arma el panel
- **THEN** responde en poco más de 6 s, catalog aparece no disponible por `timeout` y los demás están completos

#### Scenario: Servicio degradado que tarda en responder

- **GIVEN** el Redis de identity está detenido en el compose e identity tarda unos 4 s en responder su salud y sus estadísticas
- **WHEN** se arma el panel
- **THEN** identity aparece disponible con salud `degradado`, `redis` en `caido` y sus indicadores

#### Scenario: Token de servicio lento

- **GIVEN** el dashboard no tiene token vigente, identity tarda 5 s en entregarlo y los servicios responden sus estadísticas enseguida
- **WHEN** se arma el panel
- **THEN** los indicadores de todos los servicios aparecen, sin `timeout`, y el token se pide una sola vez

#### Scenario: Token de servicio que no llega

- **GIVEN** el dashboard no tiene token vigente e identity no lo entrega en 10 s
- **WHEN** se arma el panel
- **THEN** los indicadores de todos los servicios dicen `sin token de servicio` y su salud se muestra igual

#### Scenario: Formato inválido

- **GIVEN** sales responde a sus estadísticas un JSON que no cumple el contrato
- **WHEN** se arma el panel
- **THEN** sales aparece con los indicadores no disponibles por `formato inválido` y su salud según `/health/ready`

#### Scenario: Identity caída

- **GIVEN** identity no responde y el dashboard no tiene token de servicio vigente
- **WHEN** un admin con sesión ya validada arma el panel
- **THEN** identity aparece no disponible, los indicadores de los demás dicen `sin token de servicio` y su salud se muestra igual

#### Scenario: Paneles simultáneos

- **GIVEN** un servicio lento
- **WHEN** diez admins piden el panel a la vez
- **THEN** cada servicio recibe a lo sumo una consulta de salud y una de estadísticas para todos ellos

### Requirement: Caché de las consultas

El dashboard SHALL guardar en memoria la última respuesta de cada servicio por 25 s, incluidas las de no disponible, para que varios admins no multipliquen las consultas. `GET /api/v1/panel?refrescar=true` MUST consultar de nuevo a todos los servicios.

#### Scenario: Segunda consulta dentro del plazo

- **GIVEN** un panel armado hace 10 s
- **WHEN** otro admin pide el panel
- **THEN** recibe los mismos datos con su momento original y ningún servicio recibe consultas nuevas

#### Scenario: Refresco forzado

- **GIVEN** un panel armado hace 10 s
- **WHEN** un admin pide el panel con `refrescar=true`
- **THEN** cada servicio recibe consultas nuevas y los momentos se actualizan

### Requirement: Acceso solo para admin

La API y la página del panel SHALL ser solo para usuarios con `admin`. La API MUST responder 401 sin sesión y 403 a cualquier otro rol, incluidos `event_owner` y `<servicio>:admin`. La página MUST mostrar "sin permiso" a otros roles.

#### Scenario: Owner rechazado

- **GIVEN** un usuario con `event_owner`
- **WHEN** pide `GET /api/v1/panel`
- **THEN** recibe 403 y ningún servicio es consultado

#### Scenario: Sin sesión

- **GIVEN** un request sin token
- **WHEN** pide `GET /api/v1/panel`
- **THEN** recibe 401

### Requirement: Página del panel

La página `/` del dashboard SHALL mostrar, por servicio, su salud, sus dependencias, sus números y sus tablas tal como llegan en el contrato, con el motivo de los no disponibles y el momento de cada dato. MUST refrescarse sola cada 30 s y tener un botón para refrescar en el momento.

#### Scenario: Indicadores de un dominio nuevo

- **GIVEN** un servicio que suma un indicador numérico y una tabla que el dashboard nunca vio
- **WHEN** el admin abre la página
- **THEN** los ve con su etiqueta, su valor, su unidad y sus columnas, sin cambios en el dashboard

#### Scenario: Refresco manual

- **GIVEN** la página abierta
- **WHEN** el admin aprieta "Refrescar"
- **THEN** se pide el panel con `refrescar=true` y se muestran los datos nuevos

### Requirement: Servicios configurables

La lista de servicios y sus URLs internas SHALL leerse de `DASHBOARD_SERVICIOS` (`nombre=url`, separados por coma). Un valor mal formado MUST impedir el arranque nombrando la variable. Sumar un servicio MUST NOT requerir cambios de código.

#### Scenario: Servicio agregado por configuración

- **GIVEN** `DASHBOARD_SERVICIOS` con un sexto servicio `recommendations=http://recommendations:8006`
- **WHEN** el dashboard arranca y se arma el panel
- **THEN** el panel incluye `recommendations`

#### Scenario: Configuración mal formada

- **GIVEN** `DASHBOARD_SERVICIOS=sales`
- **WHEN** el dashboard arranca
- **THEN** no arranca y el error nombra `DASHBOARD_SERVICIOS`

### Requirement: Contenedor del dashboard

El dashboard SHALL correr en su propio contenedor del compose, que arranca con el resto del sistema, con interfaz en `:3007` y API en `:8007`, `depends_on` de identity sana y un healthcheck sobre `/health`. MUST NOT leer las bases de otros servicios ni tener base propia.

#### Scenario: Arranque con el sistema

- **GIVEN** el compose del repositorio
- **WHEN** se corre `docker compose up --build --wait`
- **THEN** el dashboard queda sano y `http://localhost:3007` muestra el panel al iniciar sesión como admin

### Requirement: Todos los servicios del compose en el panel

En el compose, el dashboard SHALL mostrar a todos los servicios del sistema: identity, catalog, sales, payments, notifications y recommendations. El cliente de servicio `dashboard` MUST tener `<servicio>:stats_reader` para cada uno. Un servicio que todavía no publica estadísticas MUST mostrarse con su salud y "todavía no publica estadísticas".

#### Scenario: Recommendations en el panel

- **GIVEN** el sistema levantado con `docker compose up --build --wait` y la configuración por defecto
- **WHEN** el admin abre el panel
- **THEN** ve seis servicios, y `recommendations` aparece disponible con `postgres` en `ok` y "todavía no publica estadísticas"

#### Scenario: Recommendations caído

- **GIVEN** el contenedor `recommendations` detenido
- **WHEN** el admin refresca el panel
- **THEN** `recommendations` aparece no disponible con su motivo y los otros cinco siguen completos

#### Scenario: Pedidos simultáneos con recommendations

- **GIVEN** la configuración por defecto
- **WHEN** llegan dos pedidos del panel al mismo tiempo
- **THEN** los dos reciben los seis servicios y a recommendations se lo consulta una sola vez por la caché
