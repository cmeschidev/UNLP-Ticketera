# Proposal

## Why

`/entradas` es el detalle de una entrada, y quedó con el diseño anterior a `/mis-entradas` y a la
página de la compra:

- son dos tarjetas lisas, sin la imagen del evento ni su lugar;
- la fecha dice "22/12/2026, 21:00 h a 00:00 h": sin el día de la semana, y con un "a 00:00 h"
  que confunde;
- los datos van como un formulario ("Lugar: Fila D, asiento 6"), con otro formato que los talones
  ("Fila D · Asiento 6");
- el código, el dato más importante de la página, es un texto chico que en celular se corta pegado
  a los links;
- "Ver la compra →" y "Mis entradas →" son links sueltos, mientras las otras páginas usan un botón
  principal y un link.

Sales ya guarda el lugar y las imágenes del evento, la entrada ya los trae, y el banner del evento
está en `componentes_evento.py`.

## What Changes

Rediseño de `/entradas` según `docs/mockups/sales/entrada.svg`:

- **Banner del evento:** el mismo de `/mis-entradas` y de la compra, con `imagen_hero` (o la inicial
  del evento), el nombre, "Mar 22/12/2026 · 21:00 h", el lugar y un chip con el estado de la entrada:
  "Válida" en verde, "Cancelada" en gris o "Devuelta" en naranja.
- **La entrada como un ticket grande:** con muescas a los costados y una línea de corte. Arriba, el
  sector, la ubicación ("Fila D · Asiento 6" o "General") y el precio pagado; abajo, "Código de la
  entrada" en un bloque destacado con un botón "Copiar", que muestra "Copiado" por un momento.
- **Acciones:** "Ver la compra" como botón principal, "Ver mis entradas" como link (el invitado no
  lo ve) y el número de compra como dato secundario.
- **Entrada cancelada o devuelta:** el banner atenuado, el ticket en versión compacta y apagada, el
  código tachado, sin "Copiar", y el texto "Esta entrada ya no es válida para ingresar.".
- **Celular:** ubicación y precio lado a lado, el código partido en dos líneas y los botones a todo
  el ancho.

No cambian el acceso, la elección de la entrada sin el código en la URL, "Entrada no encontrada",
el aviso de base no disponible ni la API.

## Etapa y requisitos

Etapa II. Mejora de la interfaz del cliente: no la pide `docs/requerimientos.pdf` y no cambia
ninguna regla de compra ni de tickets. Depende de `etapa2-sales-mis-entradas-visual` (lugar e
imágenes del evento en la entrada) y de `etapa2-sales-compra-visual` (`componentes_evento.py`).

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/tickets`: la página del detalle de un ticket.

## Impact

- `sales/presentation/pages/entrada.py` y `componentes_evento.py`.
- El CSS compartido de `assets/styles/ticketera.css`.
- Tests de la página. Sin cambios de dominio, de base, de API ni en otros servicios.

## Rollback

Es solo presentación: revertir el commit vuelve a la página anterior. No hay datos ni contratos que
deshacer.
