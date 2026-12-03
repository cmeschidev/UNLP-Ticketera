# Spec Delta

## MODIFIED Requirements

### Requirement: Admin inicial
Al arrancar, identity SHALL asegurar que existe una cuenta con el email y la contraseña de las
variables del admin inicial, con el rol `admin`. Si la cuenta ya existe, SHALL asegurar que tenga
el rol `admin` y no tenga `customer`, sin cambiar su contraseña. Las variables SHALL tener valores
por defecto para uso local.

#### Scenario: Primer arranque
- **GIVEN** una base vacía
- **WHEN** identity arranca sin variables definidas
- **THEN** existe una cuenta activa con el email de admin por defecto y solo el rol `admin`, y con esas credenciales se puede iniciar sesión

#### Scenario: Arranques siguientes
- **GIVEN** el admin inicial ya existe y cambió de contraseña
- **WHEN** identity vuelve a arrancar
- **THEN** sigue existiendo una sola cuenta con ese email y su contraseña no cambia

#### Scenario: Varias réplicas arrancando a la vez
- **WHEN** dos instancias de identity arrancan a la vez sobre una base vacía
- **THEN** existe una sola cuenta de admin inicial y ninguna de las dos instancias falla

### Requirement: Usuarios demo
Cuando los datos demo están activados (lo están por defecto), identity SHALL asegurar al
arrancar, de forma idempotente, que exista un usuario demo con solo el rol `event_owner` y
otro con solo el rol `customer`, con credenciales documentadas en el README.

#### Scenario: Arranque con datos demo
- **WHEN** identity arranca con los datos demo activados
- **THEN** se puede iniciar sesión con las credenciales demo de event owner y de cliente, y cada token tiene los roles esperados

#### Scenario: Datos demo desactivados
- **WHEN** identity arranca con los datos demo desactivados
- **THEN** no se crean los usuarios demo, pero sí el admin inicial

## REMOVED Requirements

### Requirement: Acceso a las entradas desde la cuenta
**Reason**: Con roles excluyentes, una cuenta ya no tiene `customer` junto con `admin` o `event_owner`, así que el
caso que cubría el link de `/cuenta` ya no se da.
**Migration**: "Mis entradas" se ofrece solo desde el menú de usuario, a quien tiene `customer` (`platform/user-menu`).
