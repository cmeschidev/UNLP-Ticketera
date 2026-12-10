# I1 — Autorización del alcance global

Status: done
Change OpenSpec: [`etapa1-catalog-gestion-eventos`](../../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
Spec: [`catalog/event-management`](../../../openspec/specs/catalog/event-management/spec.md)
Origen: auditoría del PR 1, commit `b61195e9ef1a8ab4301f8395501cca7b10bee364`
Prioridad: importante

## Contexto

`RepositorioEventosSQL` interpreta `owner_id=None` como alcance global en el filtro parametrizado y en las operaciones de detalle, edición y publicación. El repositorio no decide roles; la autorización debe resolverse en el caso de uso del PR 2 antes de construir ese valor.

## Pendiente

- `owner_id=None` solo puede originarse después de verificar el rol `admin`.
- Ningún parámetro externo puede habilitar acceso global: no debe provenir de path, query, body ni headers del request.
- Agregar pruebas de autorización para el caso de uso:
  - `admin` con alcance global permitido.
  - `event_owner` sin rol `admin` no puede obtener alcance global.
  - Un `owner_id` externo no puede falsear la identidad del propietario.

## Criterios de aceptación

- El caso de uso construye el alcance global únicamente desde el `principal` autenticado y verificado.
- Los tests demuestran que un request sin rol `admin` no puede producir `owner_id=None`.
- El repositorio mantiene su contrato actual: aplica el filtro que recibe, sin interpretar roles.

## Comments

- 2026-11-23: registrado desde la auditoría del primer PR. Debe resolverse antes de habilitar el PR 2.
- 2026-11-24: resuelto en el bloque de aplicación. `alcance_owner.py` deriva `None` solo de un
  `Principal` de usuario con el rol exacto `admin`; los cinco casos de uso rechazan roles
  insuficientes y tokens de servicio sin consultar la base. Tests unitarios y de integración
  cubren admin global, owner, owner ajeno (404), admin sin `event_owner` en listado (403) y
  que ningún parámetro externo produce alcance global. No depende de los bloques de API o UI.
- 2026-12-03: estado normalizado de `resuelto-pr2` a `done`.
