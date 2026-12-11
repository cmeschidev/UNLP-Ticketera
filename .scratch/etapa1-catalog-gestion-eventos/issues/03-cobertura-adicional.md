# I3 — Cobertura adicional

Status: done
Change OpenSpec: [`etapa1-catalog-gestion-eventos`](../../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
Spec: [`catalog/event-management`](../../../openspec/specs/catalog/event-management/spec.md)
Origen: auditoría del PR 1, commit `b61195e9ef1a8ab4301f8395501cca7b10bee364`
Prioridad: importante

## Contexto

Los tests del PR 1 cubren propiedad, doble publicación, conservación de `owner_id`, SQL parametrizado, índice y downgrade. Quedan sin cubrir tres escenarios críticos que aparecen al habilitar casos de uso, API y autorización en el PR 2.

## Pendiente

- Publicación global exitosa autorizada con `owner_id=None`.
- Edición con `inicio_venta` naive.
- Interleaving entre edición y publicación.

## Criterios de aceptación

- La publicación global exitosa demuestra que `None` solo se alcanza después de verificar `admin`.
- La edición con `inicio_venta` naive verifica el rechazo del dominio y el error esperado.
- El test de interleaving reproduce una edición entre la validación y la publicación, y comprueba el resultado definido en I2.
- Los nuevos tests quedan asociados al PR 2 de casos de uso, API o integración según corresponda.

## Comments

- 2026-11-23: registrado desde la auditoría del primer PR. Debe resolverse antes de habilitar el PR 2.
- 2026-11-24: resuelto en el bloque de aplicación. Se cubren los tres escenarios sin depender de
  los bloques de API o UI: publicación global autorizada con `owner_id=None` y `owner_id` intacto
  (integración con caso de uso y repositorio), `inicio_venta` naive rechazado en alta y edición
  (dominio y casos de uso), e interleaving edición/publicación con validación sobre el estado
  persistido (fake y PostgreSQL). La cobertura HTTP de estas mismas reglas queda para 4.3.
- 2026-12-03: estado normalizado de `resuelto-pr2` a `done`.
