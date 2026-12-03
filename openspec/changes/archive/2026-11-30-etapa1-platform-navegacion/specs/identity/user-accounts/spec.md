# Spec Delta

## ADDED Requirements

### Requirement: Destino conservado en el registro
Los links entre las páginas de login y de registro SHALL conservar `next`, en los dos sentidos. Al
crear la cuenta, la página de registro SHALL llevar al login con el aviso de cuenta creada y el mismo
`next`, codificado. `next` MUST NOT usarse como destino sin la validación del login.

#### Scenario: Registro desde un evento
- **GIVEN** un visitante que llegó al login con `next` de un evento de sales
- **WHEN** elige "Registrate", crea la cuenta e ingresa
- **THEN** vuelve al evento

#### Scenario: Registro sin destino
- **GIVEN** un visitante que abre `/registro` sin `next`
- **WHEN** crea la cuenta e ingresa
- **THEN** llega a `/mis-entradas` de sales

#### Scenario: Vuelta al login sin registrarse
- **GIVEN** un visitante en `/registro` con `next` de un evento
- **WHEN** elige "Iniciá sesión"
- **THEN** llega al login con el mismo `next`

#### Scenario: Destino externo
- **GIVEN** un visitante en `/registro?next=https://evil.example`
- **WHEN** crea la cuenta e ingresa
- **THEN** llega a `/mis-entradas` de sales y no a `evil.example`

### Requirement: Acceso a las entradas desde la cuenta
La página `/cuenta` SHALL mostrar un link a "Mis entradas" de sales a quien tiene `customer` junto con
`admin` o `event_owner`, sin consultar a sales, y MUST NOT mostrarlo a los demás.

#### Scenario: Event owner que fue cliente
- **GIVEN** un usuario con los roles `customer` y `event_owner`
- **WHEN** abre `/cuenta`
- **THEN** ve el link "Mis entradas", que lleva a `/mis-entradas` de sales

#### Scenario: Cliente
- **GIVEN** un usuario con solo `customer`
- **WHEN** abre `/cuenta`
- **THEN** no ve el link en la página, porque lo tiene en el menú

#### Scenario: Sales no disponible
- **GIVEN** sales detenido y un usuario con `customer` y `admin`
- **WHEN** abre `/cuenta`
- **THEN** la página se muestra igual, con el link
