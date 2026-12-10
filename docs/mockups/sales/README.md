# Mockups de sales

Wireframes de las pantallas de la interfaz Reflex de `sales` (`http://localhost:3003`). Cada
archivo es un SVG generado como texto: el mismo archivo es la fuente editable (con cualquier
editor de texto o con Inkscape) y se ve en el navegador.

| Ruta | Acceso | Mockup |
|---|---|---|
| `/eventos/[evento_id]` | pública (reservar exige sesión de `customer`) | [evento-disponibilidad.svg](evento-disponibilidad.svg), [evento-seleccion.svg](evento-seleccion.svg) |
| `/reservas/[reserva_id]` | dueño de la reserva o `admin` | [reserva.svg](reserva.svg) |
| `/compra/[orden_id]` | dueño de la compra o `admin` | [compra.svg](compra.svg) |
| `/mis-entradas` | sesión con rol `customer` | [mis-entradas.svg](mis-entradas.svg) |
| `/entradas` | dueño de la entrada o `admin` (la entrada se elige en "Mis entradas" o en la compra; el código no va en la URL) | [entrada.svg](entrada.svg) |

La ruta `/` no tiene pantalla propia: lleva a la entrada de tiketeAR, `/events` de catalog. El
logo lleva a la entrada y el ícono de persona es el [menú de usuario](../platform/menu-usuario.svg).

- `evento-disponibilidad.svg`: la disponibilidad del evento (estados de los asientos y cupo general).
- `evento-seleccion.svg`: la misma página con un evento a la venta: asientos seleccionados, cantidad
  del sector general, resumen con el total y el botón "Reservar", y el aviso cuando otro cliente
  tomó un asiento seleccionado.
- `reserva.svg`: el detalle de la reserva con el tiempo restante, el botón "Pagar" que lleva al
  checkout de payments ("Continuar el pago" con el pago en curso) y la variante de la reserva
  vencida.
- `compra.svg`: el estado procesando, confirmado o vencido de una orden y sus tickets.
- `mis-entradas.svg`: las entradas del cliente agrupadas por evento.
- `entrada.svg`: el detalle de una entrada (evento, lugar, estado, precio y código) y la variante
  "Entrada no encontrada".
