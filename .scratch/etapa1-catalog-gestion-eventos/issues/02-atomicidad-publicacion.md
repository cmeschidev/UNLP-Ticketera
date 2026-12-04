# I2 — Atomicidad de publicación

Status: done
Change OpenSpec: [`etapa1-catalog-gestion-eventos`](../../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
Spec: [`catalog/event-management`](../../../openspec/specs/catalog/event-management/spec.md)
Origen: auditoría del PR 1, commit `b61195e9ef1a8ab4301f8395501cca7b10bee364`
Prioridad: importante

## Contexto

`Evento.publicar()` valida el agregado y cambia `publicado = True` en memoria. La persistencia ocurre después, mediante un `UPDATE` condicional que verifica identidad, propietario y `publicado = false`. La doble publicación queda protegida, pero existe una ventana entre la validación del borrador y la escritura en PostgreSQL: una edición concurrente puede cambiar fecha, hora o venta antes de la `UPDATE`.

## Pendiente

- Evitar la carrera entre validar un borrador y actualizarlo en PostgreSQL.
- Coordinar validación y escritura transaccionalmente o bajo bloqueo.
- Si la `UPDATE` falla o no afecta filas, descartar o recargar el agregado en memoria; no devolver éxito con un agregado ya mutado.
- Agregar test de edición concurrente con publicación.

## Criterios de aceptación

- La validación usada para publicar observa el mismo estado que se persiste, ya sea por transacción única o por bloqueo/relectura.
- Un cambio concurrente que invalide el borrador impide la publicación.
- Cuando la `UPDATE` condicional no afecta filas, el caso de uso descarta o recarga el agregado y responde el error correspondiente.
- El test de interleaving edición/publicación cubre el escenario de carrera y verifica que no quede un evento publicado con datos inválidos ni un agregado en memoria incoherente.

## Comments

- 2026-11-23: registrado desde la auditoría del primer PR. Debe resolverse antes de habilitar el PR 2.
- 2026-11-24: resuelto en el bloque de aplicación. `publicar_atomico` bloquea la fila con
  `FOR UPDATE`, ejecuta la validación del dominio dentro de la transacción y confirma con la UPDATE
  condicional; `PublicarEvento` traduce los tres resultados y relee el estado persistido, sin
  devolver un agregado mutado en memoria. Tests unitarios e integración cubren doble publicación
  simultánea, edición confirmada antes de la publicación, interleaving con lock y fallo de la
  UPDATE condicional. No depende de los bloques de API o UI.
- 2026-12-03: estado normalizado de `resuelto-pr2` a `done`.
