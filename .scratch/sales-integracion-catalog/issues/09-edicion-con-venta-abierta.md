# Reglas de edición con la venta abierta

Status: wontfix

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Definir qué se puede editar de un evento con la venta abierta: no reducir la capacidad de un sector por debajo de lo vendido, no borrar un sector con ventas, y qué pasa con un cambio de precio.

## Por qué lo necesita sales

Evitar que catalog publique una configuración incompatible con lo ya vendido.

## Qué hace sales mientras tanto

No baja la capacidad de un sector por debajo de lo vendido o reservado, no borra sectores con ventas y aplica un precio nuevo solo a reservas nuevas.

## Comments
- 2026-12-03: triage. Hoy no aplica: catalog deja editar solo borradores y un evento publicado queda en solo lectura, así que no puede contradecir lo vendido. Reabrir si se habilita editar eventos publicados.
