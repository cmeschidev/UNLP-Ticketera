# Mockups de sales

Wireframes de las pantallas de la interfaz Reflex de `sales` (`http://localhost:3003`). Cada
archivo es un SVG generado como texto: el mismo archivo es la fuente editable (con cualquier
editor de texto o con Inkscape) y se ve en el navegador.

| Ruta | Acceso | Mockup |
|---|---|---|
| `/eventos/[evento_id]` | pública (reservar exige sesión de `customer`) | [evento-disponibilidad.svg](evento-disponibilidad.svg), [evento-seleccion.svg](evento-seleccion.svg) |
| `/reservas/[reserva_id]` | dueño de la reserva o `admin` | [reserva.svg](reserva.svg) |

La ruta `/` sigue siendo la página inicial con la sesión del usuario.

- `evento-disponibilidad.svg`: la disponibilidad del evento (estados de los asientos y cupo general).
- `evento-seleccion.svg`: la misma página con un evento a la venta: asientos seleccionados, cantidad
  del sector general, resumen con el total y el botón "Reservar", y el aviso cuando otro cliente
  tomó un asiento seleccionado.
- `reserva.svg`: el detalle de la reserva con el tiempo restante, el pago todavía deshabilitado y
  la variante de la reserva vencida.
