## MODIFIED Requirements

### Requirement: Cola durable con aviso de encolado
Todo envío, directo o generado por un evento, SHALL quedar en la cola durable de la base como
`pendiente` antes de entregarse. Después de confirmar la transacción, el servicio SHALL publicar un
aviso en el stream interno de Redis `notifications:cola` para que un worker entregue sin esperar el
próximo ciclo. Si Redis falla, el envío MUST quedar encolado igual, y el worker MUST seguir
entregando por sondeo periódico.

#### Scenario: Entrega inmediata
- **GIVEN** el worker esperando, con Redis disponible
- **WHEN** se encola un envío directo
- **THEN** el envío se intenta en menos de 2 segundos, sin esperar el intervalo de sondeo

#### Scenario: Redis caído al encolar
- **GIVEN** Redis detenido
- **WHEN** un servicio pide un envío directo válido
- **THEN** responde 202, el envío queda `pendiente` y se entrega en el siguiente sondeo

#### Scenario: Reinicio con envíos pendientes
- **GIVEN** envíos `pendiente` en la base y el servicio detenido
- **WHEN** el servicio arranca
- **THEN** el worker los entrega sin necesidad de un aviso nuevo
