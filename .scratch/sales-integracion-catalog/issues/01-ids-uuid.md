# Ids de evento y sector en formato UUID

Status: needs-triage

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Generar los ids de `evento` y `sector` como UUID, como indica el contrato `etapa1-catalog-contrato-eventos`, y pasar los eventos demo (`e-1`..`e-3`, `s-1`..`s-6`) a UUIDs estables.

## Por qué lo necesita sales

Unificar el formato de los ids entre servicios. Sales los guarda como texto y los envía a payments como `evento_id`.

## Qué hace sales mientras tanto

Acepta cualquier texto de hasta 36 caracteres, sin validar el formato.

## Comments
