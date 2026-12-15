# Ids de evento y sector en formato UUID

Status: ready-for-agent

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Generar los ids de `evento` y `sector` como UUID, como indica el contrato `etapa2-catalog-contrato-eventos`, y pasar los eventos demo (`e-1`..`e-3`, `s-1`..`s-6`) a UUIDs estables.

## Por qué lo necesita sales

Unificar el formato de los ids entre servicios. Sales los guarda como texto y los envía a payments como `evento_id`.

## Qué hace sales mientras tanto

Acepta cualquier texto de hasta 36 caracteres, sin validar el formato.

## Comments
- 2026-12-03: triage. Los eventos que crea un owner ya tienen id UUID; falta pasar la semilla (`e-*`, `s-*`) a UUIDs estables. Ojo: cambiar ids de la semilla obliga a migrar lo que sales y payments ya guardaron con los ids viejos.
- 2026-12-10: revisión. Los eventos y sectores nuevos ya se crean con `uuid4`; sigue pendiente solo la semilla demo (`e-*`, `s-*` en las migraciones `5759f691b78e` y `f1c9a4e6b2d8`).
- 2026-12-14 (cierre de la Etapa II): pasa a la Etapa III: solo falta la semilla demo y cambiarla obliga a migrar sales y payments.
