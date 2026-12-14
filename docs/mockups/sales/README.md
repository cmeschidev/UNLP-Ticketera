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
- `compra.svg`: la compra en sus tres estados, con el mismo banner del evento que "Mis entradas"
  (`imagen_hero`, fecha, hora y lugar) y un chip con el resultado: confirmada (las entradas como
  talones compactos, "Ver mis entradas" y "Seguir explorando eventos"; para un invitado, el aviso del
  código de compra y "Ver mi compra"), procesando el pago ("Actualizar" y "Continuar el pago") y
  vencida ("Volver al evento"). El número de compra queda como dato secundario.
- `mis-entradas.svg`: las entradas del cliente agrupadas por evento. Arriba, el próximo evento en un
  banner bajo (`imagen_hero` de catalog, encuadrada hacia arriba) con la cuenta regresiva, el nombre,
  la fecha, la hora y el lugar sobre la foto, y debajo sus entradas como talones, dos por fila.
  Después, "Próximos" ordenados por fecha, con el póster (`imagen_tile`) o la inicial del evento si no
  tiene, la cuenta regresiva y las entradas en un desplegable; y "Pasados", plegados y atenuados.
- `entrada.svg`: el detalle de una entrada con el mismo banner del evento y un chip con su estado.
  Debajo, la entrada como un ticket grande: sector, ubicación y precio arriba de la línea de corte, y
  abajo el código destacado con "Copiar". Acciones: "Ver la compra" y "Ver mis entradas" (el invitado
  no ve la segunda). Una entrada cancelada o devuelta muestra el banner atenuado, el ticket compacto
  y apagado, el código tachado y sin "Copiar". En celular el código se parte en dos líneas y los
  botones ocupan el ancho. "Entrada no encontrada" y "no disponible" no cambian.
