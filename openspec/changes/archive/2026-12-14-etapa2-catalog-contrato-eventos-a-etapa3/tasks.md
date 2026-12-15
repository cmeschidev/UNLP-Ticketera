## 1. Catalog: spec del contrato

- [x] 1.1 Validar la delta con `openspec validate etapa2-catalog-contrato-eventos-a-etapa3 --strict`.
  Se verifica cuando el comando termina sin errores.
- [x] 1.2 Confirmar que el código ya cumple el requisito modificado. Hay que comprobar que
  `version_evento` vale `1` en `services/catalog/catalog/presentation/api/schemas.py` y que existe un
  test unitario de la consulta individual que lo verifica. Si el test no existe, agregarlo. Se
  verifica con `uv run pytest services/catalog/tests/unit -k "evento and version"` en verde.
  Resultado: ya había tests de `version_evento: 1` y de consultas repetidas. Se agregó
  `test_consultas_concurrentes_de_sales_y_admin_devuelven_lo_mismo`. Suite unitaria de catalog: 761 en verde.

## 2. Documentación

- [x] 2.1 Actualizar el párrafo de `docs/arquitectura.md` sobre el contrato de eventos de Catalog. Debe
  decir que el contrato asíncrono pasa a la Etapa III y que la Etapa II entrega la sincronización HTTP.
  Se verifica leyendo el párrafo.
- [x] 2.2 Pasar `.scratch/sales-integracion-catalog/issues/11` a la Etapa III: estado, comentario
  fechado con la decisión y fila del índice `.scratch/README.md`. Se verifica leyendo el issue y el
  índice.

## 3. Verificación

- [x] 3.1 Comprobar que no quedan menciones del stream `catalog.evento` como requisito vigente en
  `docs/`, `README.md` ni `services/catalog/README.md`. Se verifica con
  `git grep -n "catalog.evento"`, cuyas coincidencias deben estar solo en archivados, bitácora o Etapa III.
- [x] 3.2 Verificar que la consulta individual sigue respondiendo igual desde un clon limpio con Docker.
  Con `docker compose up --build`, sales sincroniza un evento publicado por el aviso HTTP y
  `GET /api/v1/events/{id}` responde con `version_evento: 1`. Se verifica con la respuesta de la
  consulta y el inventario creado en sales.
  Resultado (2026-12-14, `origin/dev` en `71caf22`):
  - La consulta responde 404 en borrador, 200 con `version_evento: 1` y dos sectores una vez
    publicado, y 401 sin token.
  - El aviso funcionó después de reiniciar sales (`PUT .../inventory` 200, `resultado: creado`).
  - En el arranque limpio respondió 502: sales armó su cliente de catalog cuando identity todavía no
    atendía, y lo dejó sin token hasta reiniciarse. Es un bug previo de sales, ajeno a este change.

## Workflow follow-up

- Archivar con `openspec archive etapa2-catalog-contrato-eventos-a-etapa3 -y`.
- Después de archivar, reescribir a mano el Purpose de `openspec/specs/catalog/event-contract/spec.md`.
  Debe describir el contrato HTTP (consulta individual) y decir que el stream asíncrono pasa a la
  Etapa III, sin la frase "no habrá Etapa III".
- Correr `openspec validate --specs --strict`.
- Agregar la entrada en `docs/bitacora.md`.
- Abrir un issue en `.scratch` para el bug de sales: el cliente de catalog queda sin token de
  servicio si identity no responde en el primer uso.
