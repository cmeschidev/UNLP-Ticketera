# payments/ledger Specification

## Purpose

Define cómo payments registra el dinero de cada pago: la comisión de tiketeAR, lo que le
corresponde a cada event owner, la retención hasta que el evento termina, la liberación, las
liquidaciones a owners y los saldos que cada owner puede consultar.

## Requirements

### Requirement: Comisión congelada en el intento
Al crear un intento, payments SHALL calcular la comisión con el porcentaje y el monto fijo
vigentes (`PAYMENTS_COMISION_PORCENTAJE`, por defecto 10, y `PAYMENTS_COMISION_FIJA`, por defecto
0), redondeada a centavos hacia arriba desde la mitad, y guardarla en el intento. Cambiar la
configuración SHALL NOT alterar intentos existentes.

#### Scenario: Comisión del 10%
- **GIVEN** comisión de 10% y fijo 0
- **WHEN** se crea un intento de 15000.00
- **THEN** el intento guarda comisión 1500.00 y neto para el owner 13500.00

#### Scenario: Redondeo
- **GIVEN** comisión de 10% y fijo 0
- **WHEN** se crea un intento de 100.05
- **THEN** la comisión es 10.01 y el neto 90.04

#### Scenario: Cambio de tarifa
- **GIVEN** un intento creado con 10%
- **WHEN** payments reinicia con 12% y ese intento se aprueba
- **THEN** se asienta la comisión del 10%

#### Scenario: Comisión mayor que el monto
- **GIVEN** un fijo de 500.00
- **WHEN** se pide un intento de 300.00
- **THEN** responde 422 y no se crea el intento

### Requirement: Asientos de doble entrada
Todo movimiento SHALL registrarse como una transacción cuyos asientos al debe y al haber suman lo
mismo, en cuentas `caja:gateway:<gateway>`, `owner:<id>:retenido`, `owner:<id>:disponible`,
`tiketear:comisiones` y `egresos:liquidaciones`. Las transacciones SHALL ser inmutables.

#### Scenario: Transacción desbalanceada
- **WHEN** se intenta registrar una transacción cuyo debe y haber no coinciden
- **THEN** se rechaza y no se guarda ningún asiento

#### Scenario: Corrección
- **GIVEN** una transacción registrada
- **WHEN** hay que corregirla
- **THEN** se registra una transacción inversa y la original no se modifica ni se borra

### Requirement: Asiento de un pago aprobado
Cuando un intento se aprueba, payments SHALL registrar, en la misma transacción de base que la
aprobación, el monto al debe de `caja:gateway:<gateway>`, el neto al haber de
`owner:<id>:retenido` (o `disponible` si la retención del evento ya se liberó) y la comisión al
haber de `tiketear:comisiones`.

#### Scenario: Pago de 15000.00
- **GIVEN** un intento de 15000.00 con comisión 1500.00 del owner 42
- **WHEN** se aprueba con Mercado Pago (simulado)
- **THEN** se asientan 15000.00 al debe de `caja:gateway:mercadopago`, 13500.00 al haber de
  `owner:42:retenido` y 1500.00 al haber de `tiketear:comisiones`

#### Scenario: Aprobación procesada dos veces
- **GIVEN** un intento ya aprobado y asentado
- **WHEN** la aprobación se procesa otra vez
- **THEN** no se registra otra transacción

### Requirement: Retención por evento
El primer pago aprobado de un evento SHALL crear su retención con el `owner_id`, el `fin_evento` del
intento y `libera_en` = `fin_evento` + `PAYMENTS_DIAS_RETENCION` días (7 por defecto). Si un
intento posterior trae otro `fin_evento`, SHALL conservarse el existente y registrarse una
advertencia.

#### Scenario: Primer pago del evento
- **GIVEN** un evento sin retención con fin 2026-12-01T23:00Z
- **WHEN** se aprueba un pago de ese evento
- **THEN** existe su retención `retenida` con `libera_en` 2026-12-08T23:00Z

#### Scenario: Pagos simultáneos del mismo evento
- **WHEN** se aprueban a la vez dos pagos del mismo evento sin retención
- **THEN** existe una sola retención y los dos netos quedan en `owner:<id>:retenido`

#### Scenario: Fecha distinta en otro intento
- **GIVEN** una retención con fin 2026-12-01
- **WHEN** se aprueba un pago del mismo evento con `fin_evento` 2026-12-05
- **THEN** la retención conserva 2026-12-01 y se registra una advertencia

### Requirement: Liberación de fondos
Periódicamente, payments SHALL liberar cada retención `retenida` cuyo `libera_en` pasó: registrar
una transacción que mueve el saldo retenido de ese evento a `owner:<id>:disponible` y marcarla
`liberada`. Una retención SHALL liberarse una sola vez.

#### Scenario: Retención vencida
- **GIVEN** una retención con 27000.00 retenidos y `libera_en` hace una hora
- **WHEN** corre la liberación
- **THEN** se mueven 27000.00 a `owner:<id>:disponible` y la retención queda `liberada`

#### Scenario: Liberación concurrente
- **WHEN** dos procesos de payments corren la liberación a la vez
- **THEN** cada retención vencida se libera una sola vez

### Requirement: Administración de retenciones
Un `admin` SHALL poder bloquear y desbloquear la retención de un evento y cambiar su `fin_evento`
(lo que recalcula `libera_en`) mientras no esté `liberada`. Una retención `bloqueada` SHALL NOT
liberarse.

#### Scenario: Evento cancelado
- **GIVEN** una retención `retenida` de un evento que se canceló
- **WHEN** el admin la bloquea y llega su `libera_en`
- **THEN** la liberación no la toca y sigue `bloqueada`

#### Scenario: Evento reprogramado
- **GIVEN** una retención con fin 2026-12-01
- **WHEN** el admin cambia el fin a 2026-12-15
- **THEN** `libera_en` pasa a 2026-12-22

#### Scenario: Retención ya liberada
- **GIVEN** una retención `liberada`
- **WHEN** el admin intenta bloquearla o cambiar su fecha
- **THEN** responde 409

#### Scenario: Usuario sin rol admin
- **WHEN** un `event_owner` intenta bloquear una retención
- **THEN** responde 403

### Requirement: Liquidaciones a owners
Un `admin` SHALL poder generar liquidaciones con `POST /api/v1/liquidaciones` e `Idempotency-Key`:
por cada owner con saldo disponible mayor que 0, una liquidación por ese saldo, con la
transferencia simulada como pagada, que mueve el saldo a `egresos:liquidaciones`.

#### Scenario: Owner con saldo
- **GIVEN** el owner 42 con 27000.00 disponibles
- **WHEN** el admin genera liquidaciones
- **THEN** se crea una liquidación pagada de 27000.00 para el owner 42 y su disponible queda en 0

#### Scenario: Sin saldo
- **GIVEN** ningún owner con saldo disponible
- **WHEN** el admin genera liquidaciones
- **THEN** responde 200 con una lista vacía

#### Scenario: Pedido repetido
- **GIVEN** liquidaciones generadas con la clave `l1`
- **WHEN** se repite el pedido con `l1`
- **THEN** responde lo mismo y no se crean liquidaciones nuevas

#### Scenario: Pedidos simultáneos con claves distintas
- **WHEN** dos admins generan liquidaciones a la vez con claves distintas
- **THEN** el saldo de cada owner se liquida una sola vez

### Requirement: Saldo del owner
Un `event_owner` SHALL poder consultar en `GET /api/v1/owners/me/saldo` y en la página
`/owner/saldo` su saldo retenido, disponible y liquidado, con el detalle por evento y sus
liquidaciones. Solo SHALL ver lo propio.

#### Scenario: Owner consulta su saldo
- **GIVEN** el owner 42 con 13500.00 retenidos del evento 7 y una liquidación de 27000.00
- **WHEN** consulta su saldo
- **THEN** ve retenido 13500.00, disponible 0.00, liquidado 27000.00 y el evento 7 con su fecha de
  liberación

#### Scenario: Cliente sin rol
- **WHEN** un usuario con solo `customer` consulta `GET /api/v1/owners/me/saldo`
- **THEN** responde 403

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
