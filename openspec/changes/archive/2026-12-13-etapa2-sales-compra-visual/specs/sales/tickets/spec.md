## MODIFIED Requirements

### Requirement: Tickets en la página de la compra
Con la compra confirmada, la página `/compra/{orden_id}` SHALL listar sus tickets como talones
compactos, con el sector, la fila y el número (o "General"), el precio pagado, el estado y el código,
cada uno con un acceso a su detalle en `/entradas`. Debajo SHALL ofrecer "Ver mis entradas" como
acción principal (o "Ver mi compra" a un invitado) y un link para seguir explorando el catálogo.

#### Scenario: Compra confirmada
- **WHEN** el dueño abre la compra `PAGADA` de A1 y 3 entradas de "Campo"
- **THEN** ve 4 tickets, cada uno con su código y "Válida", y el botón "Ver mis entradas"

#### Scenario: Detalle desde la compra
- **WHEN** el dueño abre la compra `PAGADA` y elige uno de sus tickets
- **THEN** llega a `/entradas` con el detalle de ese ticket, sin el código en la URL

#### Scenario: Compra confirmada de un invitado
- **WHEN** un invitado abre su compra `PAGADA` con su cookie
- **THEN** ve sus tickets y el botón "Ver mi compra", sin "Ver mis entradas"

#### Scenario: Seguir explorando
- **WHEN** el dueño abre su compra `PAGADA`
- **THEN** ve el link "Seguir explorando eventos" al catálogo de catalog
