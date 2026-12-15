## MODIFIED Requirements

### Requirement: Caché compartida de candidatos y agregados
El motor SHALL reutilizar entre solicitudes la pasada de candidatos de catalog y el agregado de
vendidos, con TTL de 60 s por defecto. Cada operación contra Redis SHALL tener un plazo total
(0,5 s, resolución del nombre incluida) y las escrituras y contadores SHALL NOT hacer esperar a
la solicitud. Ante un fallo SHALL seguir con la fuente original, y deshabilitada SHALL no usarla.

#### Scenario: Segunda solicitud dentro del TTL
- **WHEN** dos pedidos seguidos piden candidatos con la misma zona/filtros
- **THEN** el segundo no vuelve a catalog y las estadísticas de candidatos suman un acierto

#### Scenario: Redis caído
- **WHEN** Redis no responde
- **THEN** la respuesta se calcula desde catalog/sales y el error se cuenta en las
  estadísticas del proceso; tras 5 fallos seguidos el corte deja de consultarlo por 10 s y
  después prueba con una sola operación

#### Scenario: Redis colgado no demora la respuesta
- **GIVEN** un Redis que no contesta, ni siquiera a la resolución del nombre
- **WHEN** llegan 10 solicitudes de recomendaciones a la vez
- **THEN** cada una responde en menos de 2 s, sin `INCR` aparte de la lectura
