# Tasks

Todo el change es de `services/notifications` y solo agrega datos: no hay cambios en dominio,
aplicación ni presentación. Los tests de integración usan PostgreSQL y Redis en contenedores.

## 1. Infraestructura (notifications/infrastructure y alembic)

- [x] 1.1 Migración Alembic nueva (revisa `9c3e5b7a2d41`) que inserta `verificacion-email` y `compra-confirmada` como del sistema en la versión 1, con `ON CONFLICT (nombre) DO NOTHING` y el contenido congelado en el archivo (variables y variantes según design D3 y D4); verificar con `test_migrations.py`: base nueva con las cuatro plantillas, base ya migrada que suma las dos sin tocar las otras, migrar dos veces sin cambios y una `compra-confirmada` creada antes por un admin que se conserva
- [x] 1.2 `downgrade` conservador (design D2): borra cada plantilla solo si sigue `sistema = true` y `version = 1`; verificar en `test_migrations.py` que una plantilla editada sobrevive al downgrade y que downgrade + upgrade en una base aparte deja las cuatro plantillas
- [x] 1.3 Verificar que `test_los_modelos_coinciden_con_las_migraciones` sigue pasando (la migración solo inserta datos)

## 2. Contrato de las plantillas (tests de dominio e integración)

- [x] 2.1 Test unitario que carga el contenido de las dos plantillas de la migración y comprueba que cumplen las invariantes de `Plantilla` (solo variables declaradas, sintaxis válida) y que renderizan: `verificacion-email` con y sin `nombre`; `compra-confirmada` con y sin `codigo_compra` (sin código no aparece la línea), con `entradas` de sector general y numerado, y SMS con prefijo `tiketeAR: ` y menos de 480 caracteres con un nombre de evento de 150 caracteres
- [x] 2.2 Test de integración del envío directo (`test_envios_api.py`) para cada plantilla nueva: 202 y entrega por email, `compra-confirmada` también por SMS, 422 sin `codigo` o sin `link`, 422 de `verificacion-email` por `sms`, reintento con la misma `Idempotency-Key` que da el mismo `envio_id`, y `codigo`, `link` y `codigo_compra` como `[redactado]` en el registro y ausentes en la base

## 3. Documentación

- [x] 3.1 Sumar al README de notifications (o a la sección de notifications del README raíz) las dos plantillas nuevas con sus variables (tabla de design D3); verificar que los nombres coinciden con la migración

## 4. Verificación local (antes de cualquier commit)

- [x] 4.1 Correr `uv run pytest` en `services/notifications` y `openspec validate etapa2-notifications-plantillas-compra --strict`; todo en verde
- [x] 4.2 Con Docker solamente, `docker compose up --build` desde este worktree: notifications arranca y migra, `/plantillas` (como admin) lista las cuatro plantillas del sistema, y un envío directo de cada plantilla nueva hecho con un token de servicio con `notifications:send` (el cliente `identity` lo tiene) llega a Mailpit con el logo, y el SMS de `compra-confirmada` aparece en `/fake-sms`
- [x] 4.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear

## Workflow follow-up

- Con la confirmación del usuario: commit en `feature/notifications/etapa2-notifications-plantillas-compra`, archivar el change con su entrada en `docs/bitacora.md` y abrir el PR a `service/notifications`.
- Para que sales use las plantillas hace falta darle `notifications:send` a su cliente de servicio (`SERVICE_CLIENT_SALES_ROLES`), en un change de platform o junto con `etapa2-sales-checkout-invitado`.
