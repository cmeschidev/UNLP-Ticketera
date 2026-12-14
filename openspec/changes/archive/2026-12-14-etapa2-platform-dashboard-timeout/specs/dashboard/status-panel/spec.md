## MODIFIED Requirements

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
