## MODIFIED Requirements

### Requirement: Página del detalle de un ticket
La página `/entradas` SHALL mostrar la entrada elegida a su dueño, por sesión o por la cookie de
invitado, o a un `admin`: un banner del evento con su imagen, fecha, hora, lugar y el estado de la
entrada, y la entrada como un ticket con el sector, la ubicación ("Fila D · Asiento 6" o "General"),
el precio pagado y el código. El código no SHALL aparecer en la URL. Una entrada ajena o
inexistente SHALL mostrar "Entrada no encontrada".

#### Scenario: Entrada numerada
- **GIVEN** el dueño en `/mis-entradas`
- **WHEN** elige su entrada de la fila D, asiento 6, de "Obra de teatro"
- **THEN** el navegador va a `http://localhost:3003/entradas`, sin el código en la URL
- **AND** ve el banner con "Obra de teatro", "Mar 22/12/2026 · 21:00 h", el lugar y el chip "Válida"
- **AND** ve "Platea numerada", "Fila D · Asiento 6", el precio, el código, el botón "Ver la compra"
  y el link "Ver mis entradas"

#### Scenario: Entrada de un invitado
- **GIVEN** un invitado sin sesión en la página de su compra confirmada
- **WHEN** elige una de sus entradas
- **THEN** ve el detalle con el botón "Ver la compra" y sin "Ver mis entradas"

#### Scenario: Entrada general
- **WHEN** el dueño elige una entrada de "Campo"
- **THEN** ve "Campo" y "General" como ubicación

#### Scenario: Evento sin imagen
- **GIVEN** un evento sin `imagen_hero` en catalog
- **WHEN** el dueño abre una de sus entradas
- **THEN** el banner muestra la inicial del nombre del evento

#### Scenario: Entrada ajena o inexistente
- **GIVEN** un código que no es del usuario o que no existe
- **WHEN** se abre su detalle
- **THEN** la página muestra "Entrada no encontrada"

#### Scenario: Sin entrada elegida
- **WHEN** se abre `/entradas` directamente, sin haber elegido una entrada
- **THEN** la página lleva a `/mis-entradas`

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión ni cookie de invitado abre `/entradas`
- **THEN** la página lo lleva al login de identity

#### Scenario: Base no disponible
- **GIVEN** la base de sales no responde
- **WHEN** el dueño elige una entrada
- **THEN** ve un aviso de que la entrada no se pudo consultar, sin error

## ADDED Requirements

### Requirement: Copiar el código de un ticket
El detalle de una entrada válida SHALL ofrecer un botón "Copiar" que copie el código al
portapapeles y muestre "Copiado" por unos segundos.

#### Scenario: Copiar el código
- **GIVEN** el dueño en el detalle de una entrada válida
- **WHEN** toca "Copiar"
- **THEN** el código queda en el portapapeles y el botón dice "Copiado" por unos segundos

#### Scenario: Copiar dos veces
- **GIVEN** el dueño acaba de copiar el código
- **WHEN** vuelve a tocar el botón antes de que vuelva a decir "Copiar"
- **THEN** el código se copia de nuevo y el botón sigue diciendo "Copiado"

### Requirement: Detalle de un ticket que ya no es válido
El detalle de una entrada cancelada o devuelta SHALL mostrar el chip "Cancelada" en gris o
"Devuelta" en naranja, el banner atenuado, el ticket apagado con el código tachado, sin "Copiar", y
el texto "Esta entrada ya no es válida para ingresar.".

#### Scenario: Entrada cancelada
- **GIVEN** una entrada en estado `CANCELADO`
- **WHEN** su dueño abre el detalle
- **THEN** ve el chip "Cancelada", el código tachado, "Esta entrada ya no es válida para ingresar."
  y no ve "Copiar"

#### Scenario: Entrada devuelta
- **GIVEN** una entrada en estado `DEVUELTO`
- **WHEN** su dueño abre el detalle
- **THEN** ve el chip "Devuelta" y no ve "Copiar"
