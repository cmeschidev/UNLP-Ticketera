# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Disponibilidad sin caché compartida`
- TO: `### Requirement: Disponibilidad desde una copia de pocos segundos`

## MODIFIED Requirements

### Requirement: Disponibilidad desde una copia de pocos segundos
La respuesta de disponibilidad SHALL salir de una copia del inventario del evento guardada en
Redis por 5 s como máximo o, si no hay copia, de la base de sales, que la guarda. SHALL enviarse
con `Cache-Control: no-store`, para que ningún navegador ni proxy la guarde.

#### Scenario: Cambio inmediato
- **GIVEN** una consulta que informó un asiento `DISPONIBLE`
- **WHEN** el asiento pasa a `RESERVADO` y se vuelve a consultar
- **THEN** la nueva respuesta informa el asiento `RESERVADO`

#### Scenario: Cabecera de caché
- **WHEN** se consulta la disponibilidad
- **THEN** la respuesta tiene `Cache-Control: no-store`

#### Scenario: Primera consulta sin copia
- **GIVEN** Redis no tiene la copia del evento 101
- **WHEN** se consulta su disponibilidad
- **THEN** responde con los datos de la base y la copia queda en Redis con un vencimiento de 5 s

#### Scenario: Consulta con la copia vigente
- **GIVEN** la copia del evento 101 está en Redis
- **WHEN** se consulta su disponibilidad
- **THEN** responde lo mismo que respondería la base, sin leerla

#### Scenario: Evento desconocido
- **WHEN** se consulta un evento que sales no tiene
- **THEN** responde 404 `EVENT_NOT_FOUND` y no guarda nada en Redis

## ADDED Requirements

### Requirement: Copia reescrita después de cada cambio de inventario
Después de confirmar en la base un cambio en el inventario de un evento, sales SHALL volver a leer
ese inventario de la base y reescribir su copia. Aplica a reservar, vencer una reserva, aprobar o
vencer el pago de una orden, vencer una orden sin intento, sincronizar con catalog y suspender.

#### Scenario: Después de reservar
- **GIVEN** la copia del evento 101 informa el asiento A-1 `DISPONIBLE`
- **WHEN** se reserva A-1 y se consulta la disponibilidad antes de que venza la copia
- **THEN** la respuesta informa A-1 `RESERVADO`

#### Scenario: Después de vencer una reserva
- **GIVEN** una reserva de A-1 que vence y la copia del evento en Redis
- **WHEN** la tarea de vencimiento la vence
- **THEN** la copia informa A-1 `DISPONIBLE`

#### Scenario: Después de aprobar un pago
- **GIVEN** una orden de A-1 con el pago aprobado
- **WHEN** sales aplica el resultado del pago
- **THEN** la copia informa A-1 `VENDIDO`

#### Scenario: Después de vencer un pago o una orden sin intento
- **GIVEN** una orden de A-1 cuyo pago venció, o que venció sin intento
- **WHEN** sales la vence
- **THEN** la copia informa A-1 `DISPONIBLE`

#### Scenario: Después de sincronizar o suspender
- **GIVEN** catalog cambia el nombre del evento, o el evento deja de publicarse
- **WHEN** sales lo sincroniza o lo suspende
- **THEN** la copia informa el nombre nuevo o el estado `SUSPENDIDO`

#### Scenario: Operación sin cambios
- **GIVEN** una reserva repetida con la misma clave de idempotencia
- **WHEN** sales devuelve la reserva original sin crear otra
- **THEN** la copia no cambia

#### Scenario: Refrescos que terminan desordenados
- **GIVEN** dos refrescos del evento 101, el primero leyó la base antes que el segundo
- **WHEN** el segundo escribe la copia y después escribe el primero
- **THEN** la copia queda con lo que leyó el segundo

#### Scenario: Consulta sin copia que termina después de un refresco
- **GIVEN** una consulta sin copia leyó la base y, antes de que escriba, una reserva confirmó y refrescó la copia
- **WHEN** la consulta escribe su copia
- **THEN** la escritura se descarta y la copia sigue mostrando la reserva

#### Scenario: Reservas simultáneas del mismo evento
- **GIVEN** 20 reservas simultáneas de asientos distintos del evento 101
- **WHEN** terminan todas y pasan 5 s
- **THEN** la disponibilidad informa los 20 asientos `RESERVADO`

### Requirement: Venta abierta calculada en cada consulta
`a_la_venta` SHALL calcularse en cada consulta con la hora del momento, también cuando la
respuesta sale de la copia en Redis, para que la apertura y el cierre de la venta se informen en
el momento exacto.

#### Scenario: Apertura con la copia vigente
- **GIVEN** la copia de un evento cuya venta empieza a las 10:00, guardada a las 09:59:58
- **WHEN** se consulta a las 10:00:01
- **THEN** `a_la_venta` es verdadero

#### Scenario: Cierre con la copia vigente
- **GIVEN** la copia de un evento que empieza a las 20:00, guardada a las 18:59:58
- **WHEN** se consulta a las 19:00:01
- **THEN** `a_la_venta` es falso

### Requirement: La copia no decide una reserva
Una reserva SHALL validar los lugares y la venta abierta contra la base con lock, sin consultar la
copia en Redis. Una copia vieja SHALL poder mostrar un lugar libre que ya no lo está, pero nunca
permitir reservarlo.

#### Scenario: Copia vieja que muestra un lugar libre
- **GIVEN** A-1 está `RESERVADO` en la base y una copia vieja en Redis lo informa `DISPONIBLE`
- **WHEN** otra persona intenta reservar A-1
- **THEN** la reserva se rechaza por el asiento ocupado, igual que sin caché

#### Scenario: Reservas simultáneas del mismo asiento
- **GIVEN** la copia informa A-1 `DISPONIBLE`
- **WHEN** dos personas lo reservan al mismo tiempo
- **THEN** solo una reserva se crea
