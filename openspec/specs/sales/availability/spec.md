# sales/availability Specification

## Purpose

Define cómo sales informa la disponibilidad de entradas de un evento, por sector y por asiento
numerado, tanto por su API como en la página pública del evento, sin reservar nada.

## Requirements

### Requirement: Consulta de disponibilidad
`GET /api/v1/events/{event_id}/availability` SHALL ser público y responder 200 con el evento
(id, nombre, estado, fechas, ventana de ventas y si está a la venta) y sus sectores (id de
catalog, nombre, tipo, precio, capacidad y disponibles). Los sectores numerados SHALL incluir sus
asientos con id, fila, número y estado. Los ids de catalog SHALL ser strings.

#### Scenario: Evento con sector numerado y general
- **GIVEN** el evento 101 con "Platea" numerado de 50 asientos y "Campo" general de capacidad 200
- **WHEN** se consulta `GET /api/v1/events/101/availability` sin token
- **THEN** responde 200 con los dos sectores, "Platea" con sus 50 asientos `DISPONIBLE` y
  "Campo" sin lista de asientos y con 200 disponibles

#### Scenario: Ids como strings
- **GIVEN** el evento `e-1` de catalog con el sector numerado `s-1`
- **WHEN** se consulta `GET /api/v1/events/e-1/availability`
- **THEN** la respuesta tiene `"evento_id": "e-1"`, el sector `"s-1"` y los ids de sus asientos,
  todos como strings

#### Scenario: Asientos ordenados
- **WHEN** se consulta la disponibilidad de un sector numerado
- **THEN** los asientos vienen ordenados por fila y número

#### Scenario: Precio como string decimal
- **WHEN** se consulta un sector de precio 15000
- **THEN** el precio viene como `"15000.00"`

#### Scenario: Evento desconocido
- **WHEN** se consulta un evento que sales no tiene
- **THEN** responde 404 `EVENT_NOT_FOUND`

#### Scenario: Id no numérico
- **GIVEN** sales no tiene el evento `abc`
- **WHEN** se consulta `GET /api/v1/events/abc/availability`
- **THEN** responde 404 `EVENT_NOT_FOUND`, porque `abc` es un id con formato válido

#### Scenario: Id con formato inválido
- **WHEN** se consulta un `event_id` de más de 36 caracteres o con caracteres fuera de letras,
  dígitos, `-` y `_`
- **THEN** responde 422

### Requirement: Cálculo de disponibles
Los disponibles de un sector SHALL ser `capacidad - cantidad_reservada - cantidad_vendida`. En un
sector numerado SHALL coincidir con la cantidad de asientos `DISPONIBLE`.

#### Scenario: Sector general con ventas
- **GIVEN** "Campo" de capacidad 200 con 30 reservadas y 70 vendidas
- **WHEN** se consulta la disponibilidad
- **THEN** "Campo" informa 100 disponibles

#### Scenario: Sector numerado con asientos ocupados
- **GIVEN** "Platea" de 50 asientos con 3 `RESERVADO` y 2 `VENDIDO`
- **WHEN** se consulta la disponibilidad
- **THEN** "Platea" informa 45 disponibles y cada asiento con su estado

### Requirement: Indicador de venta abierta
La respuesta SHALL indicar `a_la_venta` verdadero solo si el evento está `HABILITADO` y el momento
de la consulta está dentro de `[ventas_desde, ventas_hasta)`, donde `ventas_hasta` es el cierre
efectivo: como máximo, una hora antes de `inicia_en` (regla fija de sales, sin campo en catalog).
La disponibilidad de un evento que no está a la venta SHALL igualmente informarse.

#### Scenario: Venta abierta
- **GIVEN** un evento `HABILITADO` cuya venta empezó ayer y termina mañana
- **WHEN** se consulta
- **THEN** `a_la_venta` es verdadero

#### Scenario: Venta todavía no iniciada
- **GIVEN** un evento `HABILITADO` cuya venta empieza mañana
- **WHEN** se consulta
- **THEN** `a_la_venta` es falso y responde 200 con sus sectores

#### Scenario: Límite exclusivo
- **WHEN** se consulta exactamente en `ventas_hasta`
- **THEN** `a_la_venta` es falso

#### Scenario: Cierre fijo una hora antes del inicio
- **GIVEN** un evento `HABILITADO` que empieza a las 20:00, con la venta abierta desde antes
- **WHEN** se consulta a las 19:00
- **THEN** `a_la_venta` es falso y `ventas_hasta` informa las 19:00

#### Scenario: Un minuto antes del cierre fijo
- **GIVEN** un evento `HABILITADO` que empieza a las 20:00, con la venta abierta desde antes
- **WHEN** se consulta a las 18:59
- **THEN** `a_la_venta` es verdadero

#### Scenario: Evento cancelado
- **GIVEN** un evento `CANCELADO` con la ventana de ventas abierta
- **WHEN** se consulta
- **THEN** responde 200 con estado `CANCELADO` y `a_la_venta` falso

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

### Requirement: Consulta durante una sincronización
Una consulta de disponibilidad SHALL ver el inventario de un evento completo, antes o después de
una sincronización en curso, nunca a medio aplicar.

#### Scenario: Evento nuevo sincronizándose
- **GIVEN** una sincronización del evento 103 que todavía no terminó
- **WHEN** se consulta su disponibilidad
- **THEN** responde 404, o 200 con todos sus sectores y asientos, pero nunca con una parte

### Requirement: Página del evento
La página `/eventos/{evento_id}` de la interfaz de sales SHALL ser pública y mostrar el nombre,
las fechas y el estado de venta del evento y, por sector, su tipo, precio y disponibles; en los
numerados, el plano de asientos por fila con su estado. Solo cuando el evento está a la venta
SHALL ofrecer la selección de asientos `DISPONIBLE` y de cantidades generales para reservar.

#### Scenario: Evento a la venta
- **GIVEN** un evento a la venta con "Platea" numerada de 50 asientos y "Campo" general de 200
- **WHEN** se abre `http://localhost:3003/eventos/{evento_id}` sin sesión
- **THEN** la página muestra "Platea" con la grilla de 50 asientos y "Campo" con 200 disponibles,
  sin redirigir al login

#### Scenario: Estados de los asientos
- **GIVEN** un sector numerado con asientos en los tres estados
- **WHEN** se abre la página
- **THEN** cada asiento se distingue por su estado con una leyenda que no depende solo del color

#### Scenario: Evento que no está a la venta
- **GIVEN** un evento `CANCELADO`
- **WHEN** se abre su página
- **THEN** muestra el aviso "Evento cancelado" junto con la disponibilidad

#### Scenario: Evento inexistente
- **WHEN** se abre `/eventos/999999` o `/eventos/abc`
- **THEN** la página muestra "Evento no encontrado"

#### Scenario: Selección solo de lugares disponibles
- **GIVEN** un evento a la venta con asientos `DISPONIBLE`, `RESERVADO` y `VENDIDO`
- **WHEN** se abre la página
- **THEN** solo los asientos `DISPONIBLE` se pueden seleccionar, la cantidad de cada sector
  general no supera sus disponibles, y la página muestra el total de la selección

#### Scenario: Sin acción de reserva
- **GIVEN** un evento cuya venta no empezó, terminó, o que está suspendido o cancelado
- **WHEN** se abre su página
- **THEN** no hay ningún control que seleccione lugares ni cree una reserva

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
