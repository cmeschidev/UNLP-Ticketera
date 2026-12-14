# Proposal

## Why

La página `/compra/{orden_id}` es a donde vuelve el cliente después de pagar, y hoy no se lee bien:

- el título es "Compra #7", un número interno, y no dice para qué evento, cuándo ni dónde;
- los tickets van en una tabla de cinco columnas que en celular no entra: el código se corta y el
  botón "Ver" queda fuera de la pantalla;
- "Mis entradas", lo siguiente que el cliente quiere hacer, es un link chico al final.

Desde `etapa2-sales-mis-entradas-visual`, sales ya guarda el lugar y las imágenes del evento, y
`/mis-entradas` tiene un banner del evento y talones compactos que sirven también acá.

## What Changes

Rediseño de `/compra/{orden_id}` según `docs/mockups/sales/compra.svg`:

- **Banner del evento:** la misma franja de `/mis-entradas`, con `imagen_hero` (o la inicial del
  evento), el nombre, la fecha, la hora y el lugar, y un chip con el resultado: "Compra confirmada"
  en verde, "Procesando tu pago" en azul con un indicador de carga, "El pago venció" en rojo o
  "Compra cancelada" en gris.
- **Resumen en una línea:** cantidad de entradas y total; el número de compra pasa a ser un dato
  secundario a la derecha.
- **Compra confirmada:**
  - las entradas como talones compactos, iguales a los de `/mis-entradas`, con "Válida" y "Ver la
    entrada";
  - "Ver mis entradas" como botón principal y "Seguir explorando eventos" como link al catálogo;
  - para un invitado, se mantiene el aviso del código de compra y el botón principal pasa a ser
    "Ver mi compra".
- **Pago pendiente:** "Estamos confirmando tu pago. Tarda unos segundos y la página se actualiza
  sola.", con "Actualizar" y "Continuar el pago", con las mismas reglas que hoy.
- **Pago vencido:** "El tiempo para pagar terminó y las butacas se liberaron. Podés volver a
  elegirlas.", con "Volver al evento" como botón.

No cambian la consulta a payments, la consulta periódica, el acceso ni la API.

## Etapa y requisitos

Etapa II. Mejora de la interfaz del cliente: no la pide `docs/requerimientos.pdf` y no cambia
ninguna regla de compra. Depende de `etapa2-sales-mis-entradas-visual`, que guarda el lugar y las
imágenes del evento y define el banner y los talones.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/checkout`: la página de la compra.
- `sales/tickets`: los tickets en la página de la compra.

## Impact

- `sales/domain/compras.py` (`DatosDeEvento` con lugar e imagen) y `compras_sql.py`
  (`datos_evento`).
- `sales/application/compras.py` (`VistaCompra` con los datos del evento).
- `sales/presentation/pages/compra.py`, los componentes compartidos con `mis_entradas.py` y el CSS
  de `assets/styles/ticketera.css`.
- Tests de la página y del caso de uso. Sin migraciones ni cambios en otros servicios.
