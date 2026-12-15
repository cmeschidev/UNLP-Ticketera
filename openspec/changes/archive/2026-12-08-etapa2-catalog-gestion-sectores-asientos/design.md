# Design

## Context

Catalog (`services/catalog`) expone el catálogo público y la gestión de eventos del dueño. El
modelo actual (`Evento`, `Sector`) no tiene asientos ni `asientos_por_fila`; el repositorio SQL
rechaza borradores con sectores (`agregar` falla si `evento.sectores` no está vacío) y la UI de
owner solo edita metadatos.

Sales (`services/sales`) ya modela inventario por sector y asiento y reserva atómicamente, pero
genera asientos sintéticos desde la capacidad (`domain/listado.py`) porque Catalog no los provee.
La generación usa namespace UUID `5a1e5c47-0000-4000-8000-00000000a51e`, `uuid5(sector_id:fila:numero)`,
filas A..Z/AA.. y 10 asientos por fila.

Este change implementa solo Catalog. Sales no se modifica.

## Goals / Non-Goals

**Goals**
- Hacer a Catalog dueño de la configuración física/comercial: sectores y asientos.
- Permitir al dueño gestionar sectores en borrador con UX simple.
- Persistir asientos reales y deterministas, compatibles con los ids ya generados por Sales.
- Mantener atomicidad: crear/editar evento+sectores todo o nada.
- Exigir al menos un sector válido para publicar.
- Preservar datos existentes y compatibilidad con Sales actual.

**Non-Goals**
- No cambiar Sales, su contrato de sincronización ni su lógica de reservas/disponibilidad.
- No implementar ciclo de vida completo, caché, colas, recomendaciones ni devoluciones.
- No agregar editor gráfico de recinto ni configuración por fila.
- No agregar endpoint separado de sectores.

## Decisions

### D1. Modelo de dominio

- Extender `Sector` con `asientos_por_fila: int | None`.
  - Numerado: entero obligatorio, `1 <= asientos_por_fila <= 100`.
  - General: `None`.
- Validaciones existentes: nombre 1..100, `capacidad > 0`, `precio >= 0` finito, `es_numerado` bool.
- Nuevos límites:
  - numerado: `capacidad <= 10_000`.
  - general: `capacidad <= 100_000`.
- Restricción transitoria de rollout (aprobada): `asientos_por_fila` efectivo para publicar/guardar
  numerados es `10`. El dominio valida el rango; el caso de uso/API rechaza valores distintos de 10
  mientras rija la restricción. La UI muestra 10 deshabilitado.
- Agregar `Asiento` como entidad del agregado:
  - `id: str` (UUID5 estable).
  - `fila: str` (etiqueta de fila, hasta 10 caracteres).
  - `numero: int` (>=1).
- `Evento` mantiene `sectores: list[Sector]`; cada `Sector` numerado expone/genera asientos al
  persistir. El agregado no carga asientos para el listado público; el detalle de gestión puede
  incluir preview.

### D2. Generación determinista de asientos

Implementar función pura en Catalog, equivalente a Sales:

```text
NAMESPACE_ASIENTOS = uuid.UUID("5a1e5c47-0000-4000-8000-00000000a51e")
nombre_fila(indice): A..Z, AA..ZZ, AAA... (base 26 biyectiva, como
  `nombre_de_fila` de sales.domain.listado: divmod(n - 1, 26))
id_asiento(sector_id, fila, numero) = str(uuid5(NAMESPACE, f"{sector_id}:{fila}:{numero}"))
asientos(sector_id, capacidad, asientos_por_fila):
  para i en 0..capacidad-1:
    fila = nombre_fila(i // asientos_por_fila)
    numero = (i % asientos_por_fila) + 1
```

Invariantes:
- cantidad == capacidad.
- ids únicos.
- `(fila, numero)` único por sector.
- mismo input => mismos ids.

Esto preserva ids existentes de Sales (`e-1/s-1..s-6` semillas, ids actuales).

### D3. Persistencia

`sector`:
- agrega `asientos_por_fila INTEGER NULL`.
- agrega `orden INTEGER NOT NULL` para persistir el orden de creación/edición de los sectores.
- check de consistencia tipo/campo y `orden >= 0`.

`asiento` (nueva):
- `id VARCHAR(36) PK`.
- `sector_id VARCHAR(36) NOT NULL FK sector(id) ON DELETE CASCADE`.
- `fila VARCHAR(10) NOT NULL`.
- `numero INTEGER NOT NULL`.
- `UNIQUE(sector_id, fila, numero)`.
- índice por `sector_id`.

No se crea FK desde `sales` hacia `catalog` (regla de microservicios).

### D4. API y atomicidad

Se usa el endpoint existente de edición, no uno nuevo de sectores. Alta y edición comparten un único
DTO `EventoGestionIn` con `sectores` opcional; no se crean subclases `EventoCreacionIn` ni
`EventoEdicionIn`.

`POST /api/v1/owner/events`:
- body: `EventoGestionIn` con `sectores?: SectorGestionIn[] | null`.
- `sectores` ausente o `null`: crea el borrador sin sectores; una lista los crea junto al evento.
- crea evento borrador + sectores + asientos en una transacción.
- respuesta 201 con `EventoGestionOut`.

`PUT /api/v1/owner/events/{evento_id}`:
- body: `EventoGestionIn` con el mismo campo `sectores` opcional.
- `sectores` ausente o `null`: no toca los sectores existentes.
- `sectores` presente como lista (incluye `[]`): reemplazo completo de sectores del borrador.
- actualiza metadatos y sectores en una sola transacción.
- si falla validación/permiso/conflicto: rollback total.

`SectorGestionIn`:
- `id?: string` (solo para conservar sector existente del mismo evento).
- `nombre`, `es_numerado`, `capacidad`, `precio`, `asientos_por_fila`.

Reglas de reemplazo:
- id ausente => sector nuevo (UUID nuevo).
- id presente y pertenece al evento => conserva id; se actualiza.
- id presente pero no pertenece al evento o no existe en el evento => 422.
- ids duplicados en payload => 422.
- sectores omitidos del payload => se eliminan.
- sector numerado cambiado en layout/capacidad/tipo => regenera asientos.
- sector numerado sin cambio de layout/capacidad/tipo pero con cambio de nombre/precio => conserva
  asientos (mismo `sector_id` y layout).

Autorización:
- dueño: puede editar metadatos y sectores.
- admin: puede editar metadatos; si `sectores` viene presente => 403 (no gestiona sectores).
- otro owner: 404.

Publicación:
- `publicar_atomico` valida que exista al menos un sector válido.
- los eventos ya publicados sin sectores (anteriores a este change) siguen siendo válidos y visibles;
  la nueva exigencia se aplica solo a publicaciones nuevas.
- evento publicado: 409 ante cualquier mutación de metadatos/sectores.

Concurrencia:
- No hay control de versiones ni bloqueo optimista. La edición toma una lectura previa del evento
  para validar los ids de sector; el repositorio recién bloquea la fila al escribir y aplica
  *last-write-wins* sobre metadatos y sobre el reemplazo completo de sectores.
- Dos ediciones simultáneas de un borrador pueden pisarse: la última escritura confirmada define el
  estado final, y una lista armada con la lectura previa puede recrear un sector eliminado por la
  otra edición. Los ids de sector ajenos al evento se siguen rechazando con 422 bajo el lock.
- Es una limitación aceptada para este change; no se agrega control de versiones ni bloqueo
  optimista.

### D5. UI

Extender `owner_events.py` sin rediseño:

- Sección "Sectores" en alta/edición.
- Alta: sector inicial VIP sugerido (nombre "VIP", numerado, `asientos_por_fila=10` deshabilitado,
  capacidad/precio vacíos). Editable/eliminable. No se persiste incompleto.
- Sector general: oculta/deshabilita asientos por fila.
- Preview informativa (no seleccionable): primeras 3 filas, hasta 10 asientos por fila.
  Leyenda: "Se muestran las primeras 3 filas de N; M asientos en total".
- Guardado único (`Guardar borrador` / `Guardar cambios`): una sola petición PUT/POST.
- Error: no mostrar éxito; conservar valores en formulario.
- Borrador backend-only incluye sectores serializados.
- Publicado: metadatos y sectores solo lectura.
- Textos visibles en español ("dueño/creador del evento" donde corresponda).

### D6. Migración y preservación

Migración Alembic nueva (`down_revision='a3d8f2c6e9b1'`):

1. agregar `asientos_por_fila` nullable y `orden` nullable.
2. backfill `10` para numerados existentes, `NULL` para generales; backfill de `orden` por `id`
   dentro de cada evento (no hay dato histórico de creación).
3. crear checks y marcar `orden` como `NOT NULL`.
4. crear tabla `asiento` + unique + índice.
5. backfill de asientos existentes por SQL/Python de migración usando el mismo algoritmo.

Pre-checks (runbook, antes de ejecutar): backup; no reservas activas (`PENDIENTE`/`PROCESANDO_PAGO`
vigentes); no pagos pendientes; luego comparar ids/counts con Sales.

Verificación:
- counts por sector.
- ids de asientos iguales a los esperados por `sector_id/fila/numero`.
- no tocar `sales.*`.

### D7. Contratos y compatibilidad

- Contrato público `GET /api/v1/events`: sin cambios.
- `EventoGestionOut` agrega sectores con datos de gestión/preview, no lista completa de asientos.
- Sales sigue consumiendo listado público y generando asientos hasta change separado.
- No modificar `etapa2-catalog-contrato-eventos`.

## Risks / Trade-offs

- [Divergencia de UUID5] → función compartida por implementación equivalente y test de vectores
  dorados contra Sales.
- [Publicar layout != 10 antes de adaptar Sales] → backend rechaza valor distinto de 10.
- [Pérdida de datos al guardar] → transacción única y borrador backend-only.
- [IDOR/BOLA por ids de sector] → validar pertenencia al evento y dueño; rechazar ids ajenos.
- [Payload grande] → preview limitada a 3 filas; no exponer todos los asientos.
- [Race con publicación] → lock de fila de evento y condiciones de borrador.
- [Ediciones simultáneas de un borrador] → *last-write-wins* aceptado: no hay control de versiones
  ni bloqueo optimista; dos ediciones pueden pisarse y recrear sectores de una lectura previa.

## Migration Plan

1. Merge de código + migración.
2. Tomar backup en entorno dev/pruebas.
3. Verificar que no haya reservas activas ni pagos pendientes.
4. Ejecutar `alembic upgrade head` en servicio catalog.
5. Ejecutar verificación de conteos e ids.
6. Si falla verificación: restaurar backup y no desplegar adaptación de Sales.

Rollback: downgrade Alembic + revert de código solo antes de que Sales consuma asientos de Catalog.

## Open Questions

Sin decisiones pendientes de aprobación. La restricción `asientos_por_fila == 10` es transitoria y
se retirará en el change de adaptación de Sales.