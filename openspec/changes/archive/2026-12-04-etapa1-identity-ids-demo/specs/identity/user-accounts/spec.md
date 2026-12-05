## MODIFIED Requirements

### Requirement: Usuarios demo
Cuando los datos demo están activados (lo están por defecto), identity SHALL asegurar al
arrancar, de forma idempotente, que exista un usuario demo con solo el rol `event_owner` y
otro con solo el rol `customer`, con credenciales documentadas en el README. Al crearlos SHALL
usar ids fijos: `00000000-0000-4000-8000-000000000101` para el event owner y
`00000000-0000-4000-8000-000000000102` para el cliente. SHALL NOT cambiar el id de un usuario demo
que ya existe.

#### Scenario: Arranque con datos demo
- **WHEN** identity arranca con los datos demo activados
- **THEN** se puede iniciar sesión con las credenciales demo de event owner y de cliente, y cada token tiene los roles esperados

#### Scenario: Ids fijos de los usuarios demo
- **GIVEN** una base sin usuarios demo
- **WHEN** identity arranca con los datos demo activados
- **THEN** el token del event owner demo tiene `sub` `00000000-0000-4000-8000-000000000101` y el del cliente demo `00000000-0000-4000-8000-000000000102`

#### Scenario: Usuario demo anterior a los ids fijos
- **GIVEN** una base donde el event owner demo ya existe con otro id
- **WHEN** identity arranca con los datos demo activados
- **THEN** el usuario conserva su id, no se crea otro y el log registra `usuario_demo_con_id_distinto`

#### Scenario: Datos demo desactivados
- **WHEN** identity arranca con los datos demo desactivados
- **THEN** no se crean los usuarios demo, pero sí el admin inicial
