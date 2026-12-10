# Spec Delta

## ADDED Requirements

### Requirement: Acceso al saldo desde el encabezado
El encabezado de las páginas de payments SHALL mostrar el link "Mi saldo", que lleva a
`/owner/saldo`, a los usuarios con el rol `event_owner`, y MUST NOT mostrarlo a los demás.

#### Scenario: Event owner
- **GIVEN** un usuario con el rol `event_owner`
- **WHEN** abre una página de payments con encabezado
- **THEN** el encabezado muestra "Mi saldo", que lleva a `/owner/saldo`

#### Scenario: Otros usuarios
- **GIVEN** un cliente, un administrador sin el rol `event_owner` o un visitante
- **WHEN** abre una página de payments con encabezado
- **THEN** el encabezado no muestra "Mi saldo"
