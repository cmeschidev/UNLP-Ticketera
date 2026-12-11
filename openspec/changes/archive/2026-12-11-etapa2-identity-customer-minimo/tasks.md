# Tasks

## 1. identity — dominio

- [x] 1.1 En `identity/domain/usuario.py`, agregar `CustomerObligatorio(OperacionNoPermitida)` y hacer que `revocar_rol` lo lance al revocar `customer` a una cuenta que lo tiene y no tiene otro rol de negocio (D1); verificar con tests en `tests/unit/test_domain_usuario.py`: revocar `customer` a `[customer]` y a `[customer, catalog:moderator]` falla sin cambiar los roles, a `[event_owner]` devuelve lista vacía, y revocar `event_owner` a `[event_owner]` sigue devolviendo `customer`

## 2. identity — aplicación y API

- [x] 2.1 Verificar que `RevocarRol` traduce el error a `Conflicto` sin cambios de código y cubrirlo en `tests/unit/test_app_cuentas_y_roles.py`: 409 con el mensaje, sin eventos en el outbox, y dos revocaciones seguidas responden 409
- [x] 2.2 Actualizar la descripción OpenAPI de `DELETE /api/v1/users/{usuario_id}/roles/{rol}` y su respuesta 409 en `presentation/api/users.py`; verificar con un test de integración en `tests/integration/test_api_users.py` (`DELETE .../roles/customer` → 409 y la cuenta sigue con `customer`) y con `tests/unit/test_openapi.py`
- [x] 2.3 Test de integración con requests concurrentes en `tests/integration/test_api_users.py`: revocación de `customer` y asignación de `event_owner` a la vez sobre `[customer]`; el usuario termina con `[event_owner]` y la revocación responde 409 o 200 (D2)

## 3. identity — presentación

- [x] 3.1 En `presentation/pages/admin_usuarios.py`, `_acciones` marca `customer` como no quitable (D3); verificar con un test en `tests/unit/test_pages.py` (o el de la página de usuarios) que una fila con `customer` y `catalog:moderator` tiene `quitable` solo en el permiso de servicio

## 4. identity — infraestructura

- [x] 4.1 Agregar la migración de datos después de `c4e1a7d2f905` que asigna `customer` a toda cuenta sin rol de negocio, activa o no, sin eventos y con downgrade vacío (D4); verificar en `tests/integration/test_migrations.py`: una cuenta activa sin roles, una desactivada sin roles y una con solo `catalog:moderator` quedan con `customer`, la tercera conserva su permiso, no se escribe en el outbox, y migrar dos veces no cambia nada; `test_el_modelo_coincide_con_las_migraciones` sigue pasando

## 5. Documentación

- [x] 5.1 Actualizar la sección de roles de `services/identity/README.md`: `customer` no se revoca directamente (409) y la migración repara las cuentas sin rol de negocio; verificar que el texto coincide con la spec

## 6. Verificación

- [x] 6.1 Correr `uv run pytest` en `services/identity`, `uv run ruff check` y `uv run ruff format --check` desde la raíz, y `openspec validate etapa2-identity-customer-minimo --strict`; todo en verde
- [x] 6.2 Con Docker solamente, `docker compose up --build` desde este worktree: con la base local existente, identity arranca y aplica la migración; en `/admin/usuarios`, `customer` no tiene "Quitar"; por API, `DELETE /api/v1/users/{id}/roles/customer` responde 409; revocar `event_owner` a un owner sigue devolviendo `customer`; `cliente@ticketera.local` puede iniciar sesión y reservar
- [x] 6.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear

## Workflow follow-up

- Después de la confirmación: commits de propuesta, implementación y archivo (`openspec archive`), con su entrada en `docs/bitacora.md`, y PR a `service/identity` con título `feat(identity): ...`.
- Pasar a `done` el issue 04 de `.scratch/admin-sin-customer/` en la carpeta principal (rama de platform).
