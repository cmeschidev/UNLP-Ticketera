# Fin de la venta

Status: done

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Agregar el fin de la ventana de venta (hoy solo existe `inicio_venta`).

## Por qué lo necesita sales

Cerrar la venta en el momento que decide el owner.

## Qué hace sales ahora

Cierra la venta de forma fija una hora antes del inicio del evento, sin campo configurable en
catalog: la ventana persistida sigue siendo [`inicio_venta`, inicio) y el cierre efectivo
(`min(ventas_hasta, inicia_en − 1 h)`) se aplica al informar la disponibilidad, al mostrar la
ventana en la interfaz y al validar reservas de clientes con sesión y de invitados. Las reservas
ya creadas conservan su contrato: su checkout no se ve afectado por el cierre.

## Comments
- 2026-12-03: triage. Independiente del contrato: un campo más en el evento, en el formulario del owner y en `GET /api/v1/events`.
- 2026-12-11: estado `done` por decisión de alcance: en lugar de un campo configurable por owner en catalog, la venta cierra de forma fija una hora antes del inicio como regla de negocio de sales (backend y reflejo en la interfaz, para registrados e invitados). No se agrega ningún campo en catalog y no cambia el comportamiento de las reservas vigentes (su checkout sigue pagable hasta `vence_en` si el evento sigue `HABILITADO`).
