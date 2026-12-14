# tiketeAR

Ticketera virtual de eventos: los event owners diseñan y publican eventos, y los clientes compran
entradas numeradas o por sector. Un solo contexto para todos los servicios.

## Compra

**Comprador invitado**:
Persona que reserva y paga entradas sin iniciar sesión y sin cuenta en identity; sus datos viven en
la orden de sales. Ver [ADR-0002](docs/adr/0002-comprador-invitado-sin-cuenta.md).
_Avoid_: usuario anónimo, guest, cliente sin cuenta

**Dueño de la reserva**:
El usuario con sesión o el token de invitado con el que se creó una reserva; queda fijo desde la
creación y es el único que puede verla y pagarla.
_Avoid_: titular, propietario

**Token de invitado**:
Secreto aleatorio que sales emite en la primera reserva sin sesión y que identifica al comprador
invitado como dueño de sus reservas y órdenes.
_Avoid_: token de sesión, cookie de invitado

**Código de verificación**:
Código de 6 dígitos que sales manda al email del comprador invitado para confirmar ese email antes
de pagar una orden.
_Avoid_: OTP, PIN

**Código de compra**:
Credencial que recibe el comprador invitado al aprobarse el pago y que, junto con su email o en el
link del mail, da acceso a esa orden y sus tickets.
_Avoid_: código de reserva, localizador, código del ticket

**Token de checkout**:
Secreto que payments emite para el intento de pago de un comprador invitado y que autoriza su
página de checkout en lugar de la sesión.
_Avoid_: token de pago, link de pago

## Caché

**Versión del catálogo**:
Número que identifica el estado del listado público de eventos y que cambia cada vez que se publica
un evento; una copia guardada con otra versión ya no vale. Ver
[ADR-0003](docs/adr/0003-estrategia-de-cache.md).
No es la versión de un evento (`version_evento` en la consulta entre servicios), que identifica
los cambios de un evento individual.
_Avoid_: versión de la caché, generación

**Interruptor de caché**:
Configuración de cada servicio que enciende o apaga su caché; apagada, el servicio responde siempre
desde su base, por ejemplo para comparar corridas del stress test.
_Avoid_: feature flag, modo sin caché
