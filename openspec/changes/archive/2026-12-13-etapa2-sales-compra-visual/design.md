# Design

## Context

- `ActualizarCompra` devuelve `VistaCompra(orden, reserva, evento_nombre, tickets,
  pago_consultado)`. Para el nombre lee `DatosDeEvento` con `datos_evento`, que también usa el
  checkout para pedirle el intento a payments.
- Desde `etapa2-sales-mis-entradas-visual`, `estado_venta_evento` guarda `lugar`, `imagen_hero` e
  `imagen_tile`, y `mis_entradas.py` tiene el banner (`imagen_evento` con contenido encima), el
  talón compacto (`fila_ticket`), `formatear_fecha`, `url_de_imagen` y los textos de estado de
  `/entradas` (`TEXTOS_ESTADO`).
- La orden puede estar `PENDIENTE`, `PAGADA`, `VENCIDA` o `CANCELADA`. Hoy `CANCELADA` se muestra
  con el valor crudo.

## Goals / Non-Goals

**Goals:** que al volver de payments el cliente vea en un vistazo el resultado, el evento y sus
entradas, y que la página se lea bien en celular.

**Non-Goals:** cambiar la consulta a payments, la consulta periódica, el acceso o la API; rediseñar
`/mi-compra` o `/entradas`; agregar el evento al calendario o compartirlo.

## Decisions

- **Datos del evento desde `DatosDeEvento`.** Se le suman `lugar` e `imagen_hero`, opcionales, y
  `VistaCompra` lleva el `DatosDeEvento` completo (o `None` si el evento no existe), además de
  `evento_nombre`, que se conserva para no tocar a quien ya lo usa. Payments no recibe los campos
  nuevos: el pedido del intento se arma campo por campo.
- **Componentes compartidos en un módulo propio.** El banner, el talón compacto, la fecha y la URL
  de la imagen pasan de `mis_entradas.py` a `sales/presentation/pages/componentes_evento.py`, y las
  dos páginas los importan de ahí. Así el banner de la compra y el de mis entradas no se separan.
- **Chip por estado:**

  | Estado | Chip | Color |
  |---|---|---|
  | `PAGADA` | "Compra confirmada", con tilde | verde |
  | `PENDIENTE` | "Procesando tu pago", con indicador de carga | azul |
  | `VENCIDA` | "El pago venció" | rojo |
  | `CANCELADA` | "Compra cancelada" | gris |

- **Resumen:** "N entradas · Total $ X" con la cantidad de ítems de la reserva, porque con la compra
  pendiente todavía no hay tickets; "Compra #N" a la derecha, más chico.
- **Acciones por estado:** confirmada con sesión, "Ver mis entradas" (botón) y "Seguir explorando
  eventos" (link a `{CATALOG_UI_URL}/events`); confirmada de un invitado, "Ver mi compra" (botón) y
  el mismo link; pendiente, "Actualizar" y "Continuar el pago" (igual que hoy); vencida, "Volver al
  evento" (botón a `/eventos/{evento_id}`).
- **Textos.** El pendiente dice "Estamos confirmando tu pago. Tarda unos segundos y la página se
  actualiza sola." y el vencido "El tiempo para pagar terminó y las butacas se liberaron. Podés
  volver a elegirlas.". Los escenarios que hoy esperan "Estamos procesando tu pago" pasan a esperar
  el chip "Procesando tu pago".

## Risks / Trade-offs

- **Mover componentes de `mis_entradas.py`:** un cambio de estilo en el banner afecta a las dos
  páginas. Es lo buscado, y los tests de render de las dos páginas lo cubren.
- **Evento borrado o no sincronizado:** si `datos_evento` no encuentra el evento, el banner muestra
  "Evento {id}" con la inicial y sin fecha ni lugar, como hoy muestra el nombre.
