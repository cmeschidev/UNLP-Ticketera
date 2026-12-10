# Proposal

## Why

En `dev`, Catalog modela sectores solo con nombre, tipo (`es_numerado`), capacidad y precio, y no
modela asientos individuales. La UI y la API de gestión de eventos crean borradores sin sectores y
la publicación no exige una configuración comercial válida. En Sales, la venta numerada y por zona
ya existe, pero las butacas de sectores numerados se generan de forma sintética a partir de la
capacidad (`sales.domain.listado`), porque Catalog no publica asientos reales. Esto deja una brecha
entre la consigna (entradas numeradas por asiento específico y no numeradas por zona) y el modelo
de datos real.

Este change hace a Catalog responsable de la configuración física y comercial del evento: sectores y
asientos. Sales mantiene inventario, disponibilidad, reservas, retenciones y ventas.

## What Changes

- Extiende el modelo de sectores de Catalog con `asientos_por_fila` y validaciones por tipo de
  sector.
- Agrega una tabla propia de asientos en Catalog y genera asientos deterministas para sectores
  numerados.
- Permite que solo el dueño del evento agregue, modifique y elimine sectores en borrador, desde la
  creación y la edición existente.
- Hace atómica la persistencia de metadatos y sectores en la edición: si una validación falla, no
  se persiste ningún cambio.
- Exige al menos un sector válido para publicar.
- Mantiene la inmutabilidad comercial después de publicar (sectores, asientos, capacidad y precio).
- Extiende la UI de alta/edición con gestión de sectores y previsualización informativa simple.
- Agrega migración aditiva y backfill compatible con los identificadores deterministas ya usados
  por Sales.

## Capabilities

### New Capabilities
- `catalog/sector-management`: gestión de sectores y asientos de eventos en borrador, generación
  determinista, previsualización y preservación de datos existentes.

### Modified Capabilities
- `catalog/event-management`: la creación/edición/publicación de borradores incorpora sectores,
  validación de propiedad de sectores y regla de publicación con al menos un sector válido.

## Impact

- **catalog/domain**: `sector`, nuevo `asiento`, reglas de `evento`, validaciones y errores.
- **catalog/infrastructure**: modelos SQLModel, repositorio SQL, migración Alembic y backfill.
- **catalog/application**: casos de uso de creación, edición y publicación.
- **catalog/presentation**: schemas API, endpoint de owner existente y página de gestión.
- **sales**: sin cambios de código. Se preserva compatibilidad de ids de asientos.
- **identity/payments/platform**: sin impacto.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`. Cubre el desafío funcional de gestión de eventos por dueños
(diseño/publicación con sectores y precios) y habilita la base de datos real para entradas
numeradas (asiento específico) y no numeradas (por zona), sin tocar la lógica de venta de Sales.
No cubre recomendación, caché, colas, devoluciones ni ciclo de vida completo del evento.

## Rollback plan

- Si el change no se mergea: revertir la rama/commit del change; no hay efecto en datos ni
  contenedores.
- Si ya se aplicó en un entorno de desarrollo: revertir el código y ejecutar downgrade Alembic solo
  antes de que Sales consuma asientos reales de Catalog. El downgrade elimina la tabla `asiento` y
  la columna `asientos_por_fila`; no elimina eventos ni sectores existentes.
- No ejecutar rollback destructivo sobre datos de ventas. Ante incompatibilidad detectada en la
  verificación de preservación, detener la migración y restaurar el backup tomado en el pre-check.

## Fuera de alcance

- Ciclo de vida completo del evento: suspensión, cancelación, reprogramación.
- Devoluciones, caché, colas/control de carga, recomendaciones.
- Contrato definitivo Catalog–Sales y adaptación de Sales.
- Sustituir el polling actual por eventos de dominio.
- Editor gráfico de recinto, pasillos, geometrías, colores, configuración por fila o
  reordenamiento de sectores.
- Feature flags o mecanismos dinámicos de rollout.
- Migración en caliente para producción; el entorno actual es de desarrollo/pruebas.

## Decisiones aprobadas

- Asientos persistidos en tabla propia de Catalog.
- Edición atómica por `PUT /api/v1/owner/events/{evento_id}` (sin endpoint separado de sectores).
- `POST /owner/events` puede recibir sectores opcionales.
- Solo el dueño gestiona sectores; admin consulta y mantiene atribuciones de metadatos de Etapa I.
- Restricción transitoria: 10 asientos por fila (UI deshabilitada con valor 10, backend exige 10).
- Capacidad numerada: 1..10.000; capacidad general: 1..100.000; asientos por fila de dominio 1..100.
- Preview: primeras 3 filas, hasta 10 asientos por fila.
- Orden de sectores estable por creación; sin reordenamiento.
- Nomenclatura de filas compatible con Sales: A..Z, AA..ZZ, AAA...
- Contrato Catalog–Sales en change independiente.
