## ADDED Requirements

### Requirement: Código de compra
Al aprobarse el pago de una orden de invitado, sales SHALL asignarle un código de compra de 10
caracteres de un alfabeto sin caracteres ambiguos (sin `0`, `O`, `1`, `I` ni `L`), que se muestra en
grupos de 4, 4 y 2 (`K7QF-M2XP-9R`), y guardar solo su hash. El código SHALL ser siempre el mismo
para esa orden, no vencer y no mostrarse en ninguna página: llega solo por la confirmación. Las
órdenes de usuarios no SHALL tener código de compra.

#### Scenario: Código al confirmar la compra
- **GIVEN** la orden `PENDIENTE` de un invitado con su intento `aprobado`
- **WHEN** sales aplica el resultado
- **THEN** la orden queda `PAGADA` con el hash de un código de compra, y la base no guarda el código
  en claro

#### Scenario: Orden de un usuario
- **WHEN** se aprueba el pago de la orden de un `customer`
- **THEN** la orden queda sin código de compra

#### Scenario: Resultado aplicado dos veces
- **WHEN** el mismo pago aprobado se aplica desde la tarea periódica y desde la página a la vez
- **THEN** la orden tiene un solo código de compra, el mismo que llega por mail

### Requirement: Ver mi compra por la API
`POST /api/v1/orders/consulta` SHALL recibir el código de compra junto con el email del comprador o
con el id de la orden, sin sesión ni token de invitado, y responder 200 con la orden y sus tickets.
El código SHALL compararse sin distinguir mayúsculas ni guiones, y el email sin distinguir
mayúsculas. Cualquier combinación que no corresponda a una orden pagada de invitado SHALL responder
404 `PURCHASE_NOT_FOUND`, con el mismo mensaje en todos los casos.

#### Scenario: Email y código
- **GIVEN** la orden 55 de "ana@example.com" pagada, con el código `K7QF-M2XP-9R`
- **WHEN** se llama con `{"email": "Ana@Example.com", "codigo": "k7qfm2xp9r"}`
- **THEN** responde 200 con la orden 55 `PAGADA` y sus tickets

#### Scenario: Orden y código
- **WHEN** se llama con `{"orden_id": 55, "codigo": "K7QF-M2XP-9R"}`
- **THEN** responde 200 con la orden 55 y sus tickets

#### Scenario: Código equivocado
- **WHEN** se llama con el email de la orden 55 y otro código
- **THEN** responde 404 `PURCHASE_NOT_FOUND`

#### Scenario: Email de otro comprador
- **WHEN** se llama con el código de la orden 55 y otro email
- **THEN** responde 404 `PURCHASE_NOT_FOUND`, con el mismo mensaje que un código equivocado

#### Scenario: Orden sin código
- **WHEN** se llama con el id de la orden de un `customer` o de una orden de invitado sin pagar
- **THEN** responde 404 `PURCHASE_NOT_FOUND`

#### Scenario: Solicitud incompleta
- **WHEN** se llama sin código, sin email ni id de orden, o con los dos
- **THEN** responde 422

#### Scenario: Consultas repetidas
- **WHEN** se repite la misma consulta correcta varias veces
- **THEN** todas responden 200 con la misma orden y sus tickets

### Requirement: Límites de "Ver mi compra"
Sales SHALL contar los intentos fallidos de "Ver mi compra" por IP y por email, en ventanas de
`SALES_MI_COMPRA_VENTANA_MINUTOS` (15). Al llegar a `SALES_MI_COMPRA_INTENTOS` (5) en una ventana,
SHALL responder 429 `TOO_MANY_ATTEMPTS` con `Retry-After`, aunque el código sea correcto. Si Redis no
responde, SHALL dejar pasar las consultas y registrar un aviso en el log.

#### Scenario: Quinto intento fallido
- **GIVEN** 5 intentos fallidos desde la misma IP en los últimos 15 minutos
- **WHEN** esa IP consulta con el email y el código correctos
- **THEN** responde 429 `TOO_MANY_ATTEMPTS` con `Retry-After`

#### Scenario: Mismo email desde varias IP
- **GIVEN** 5 intentos fallidos con "ana@example.com" desde IP distintas
- **WHEN** se consulta con "ana@example.com" desde otra IP
- **THEN** responde 429 `TOO_MANY_ATTEMPTS`

#### Scenario: Intentos correctos
- **WHEN** una IP hace 10 consultas correctas seguidas
- **THEN** todas responden 200

#### Scenario: Intentos fallidos simultáneos
- **WHEN** una IP envía 10 consultas fallidas simultáneas
- **THEN** a lo sumo 5 responden 404 y las demás 429

### Requirement: Página "Ver mi compra"
La página `/mi-compra` SHALL pedir el email y el código de compra y, si son correctos, mostrar el
evento, el estado de la compra y sus entradas con su sector, asiento y código público. Con
`?orden=<id>&codigo=<código>` en la URL SHALL consultar la compra al abrirse y sacar el código de la
URL. Un error SHALL mostrar "No encontramos una compra con esos datos", y un límite alcanzado,
"Demasiados intentos, probá de nuevo en unos minutos". La página no SHALL exigir sesión.

#### Scenario: Link del mail
- **WHEN** el invitado abre el link `/mi-compra?orden=55&codigo=K7QF-M2XP-9R` del mail
- **THEN** ve su compra y sus entradas, y la URL queda en `/mi-compra`

#### Scenario: Email y código a mano
- **WHEN** el invitado escribe su email y su código y presiona "Ver mi compra"
- **THEN** ve su compra y sus entradas

#### Scenario: Datos incorrectos
- **WHEN** escribe un código equivocado
- **THEN** ve "No encontramos una compra con esos datos"

#### Scenario: Otro dispositivo
- **GIVEN** un navegador sin la cookie de invitado ni sesión
- **WHEN** abre el link del mail
- **THEN** ve la compra igual
