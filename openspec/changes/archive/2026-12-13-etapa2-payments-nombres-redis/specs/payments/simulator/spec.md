## MODIFIED Requirements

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
