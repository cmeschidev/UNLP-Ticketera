# payments/simulator Specification

## Purpose

Define la página de simulación de payments, que permite a un administrador crear compras de
prueba como si fuera sales y ver cada paso del pago, sin que exista todavía la compra en sales.

## Requirements

### Requirement: Acceso al simulador
La página `/simulador` SHALL existir solo con `PAYMENTS_SIMULADOR=true` y SHALL exigir el rol
`admin`. Sin la variable en `true`, la ruta SHALL responder como página inexistente.

#### Scenario: Simulador deshabilitado
- **GIVEN** `PAYMENTS_SIMULADOR=false`
- **WHEN** un admin abre `/simulador`
- **THEN** ve la página de no encontrado

#### Scenario: Usuario sin rol admin
- **GIVEN** el simulador habilitado
- **WHEN** lo abre un usuario con rol `customer`
- **THEN** ve el aviso de acceso no autorizado

### Requirement: Orden simulada por la API real
El simulador SHALL crear la orden de prueba (owner, evento, nombre, fin del evento, monto)
llamando a `POST /api/v1/intentos-de-pago` con el token del cliente de servicio
`payments-simulador` y una `Idempotency-Key`, con el admin como `cliente_id`, y SHALL ofrecer el
enlace al checkout.

#### Scenario: Crear una orden
- **GIVEN** el simulador habilitado y el cliente `payments-simulador` configurado
- **WHEN** el admin crea una orden de 15000.00 para "Recital X"
- **THEN** se crea un intento por la API con un token de servicio y se muestra el enlace a su
  checkout

#### Scenario: identity no disponible
- **GIVEN** identity no responde y no hay token de servicio vigente
- **WHEN** el admin crea una orden
- **THEN** el simulador muestra que no pudo obtener el token de servicio y no se crea nada

#### Scenario: Doble clic en crear
- **WHEN** el admin pulsa "Crear orden" dos veces seguidas con los mismos datos
- **THEN** se crea un solo intento

### Requirement: Línea de tiempo del pago
Para la orden seleccionada, el simulador SHALL mostrar en orden cronológico la creación del
intento, cada cobro iniciado, cada webhook recibido (válido o rechazado), cada consulta de
conciliación, cada cambio de estado y cada evento publicado, actualizándose sin recargar.

#### Scenario: Pago aprobado
- **GIVEN** una orden simulada que el admin pagó y aprobó en Mercado Pago (simulado)
- **WHEN** mira la línea de tiempo
- **THEN** ve la creación, el cobro iniciado, el webhook válido, el cambio a `aprobado` y la
  publicación de `payments.pago.aprobado`

### Requirement: Eventos vistos por sales
El simulador SHALL leer el stream `payments.pago` con su propio grupo de consumidores y mostrar los
eventos recibidos, como los vería sales, con su `event_id` y su `data`.

#### Scenario: Evento recibido
- **GIVEN** un intento simulado que se aprobó
- **WHEN** el relay publica el evento
- **THEN** el panel muestra `payments.pago.aprobado` con la `orden_id` de la orden

### Requirement: Fallas de los gateways en caliente
El simulador SHALL permitir cambiar, sin reiniciar, las fallas de cada gateway simulado (caído,
latencia, tasa de error, perder webhooks) y SHALL mostrar el estado actual del circuit breaker de
cada gateway. Las fallas SHALL guardarse en Redis en `payments:simulador_de_pagos:<gateway>:fallas`,
compartidas por todos los procesos.

#### Scenario: Tirar Mercado Pago
- **WHEN** el admin marca Mercado Pago (simulado) como caído y se hacen 5 llamadas
- **THEN** el simulador muestra su circuito abierto y el checkout lo ofrece deshabilitado

#### Scenario: Clave de las fallas
- **WHEN** el admin cambia la latencia de MODO (simulado) a 500 ms
- **THEN** Redis guarda `latencia_ms` 500 en `payments:simulador_de_pagos:modo:fallas`

### Requirement: Ledger y retenciones en el simulador
El simulador SHALL mostrar los saldos de las cuentas del ledger y las retenciones, y SHALL permitir
forzar la liberación de una retención (pone `libera_en` en el momento actual) y generar
liquidaciones.

#### Scenario: Forzar liberación
- **GIVEN** una retención `retenida` con 13500.00 que libera en 7 días
- **WHEN** el admin pulsa "Forzar liberación" y corre la liberación
- **THEN** la retención queda `liberada` y el owner tiene 13500.00 disponibles

#### Scenario: Liquidar desde el simulador
- **GIVEN** el owner 42 con 13500.00 disponibles
- **WHEN** el admin pulsa "Generar liquidaciones"
- **THEN** aparece una liquidación de 13500.00 para el owner 42 y su disponible queda en 0
