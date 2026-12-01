# Tasks

## 1. identity: dominio

- [x] 1.1 Implementar `puede_administrar_rol(actor, rol, cuenta)` y `Actor(id, roles)` según D3. Escribir tests unitarios con todas las combinaciones de actor (`admin`, `identity:admin`, ambos, otro `<servicio>:admin`, ninguno), rol (común, `admin`, `identity:admin`, `<servicio>:admin`) y cuenta (propia, ajena común, ajena con `admin`, ajena con `identity:admin`). Verificar con `uv run pytest tests/unit`
- [x] 1.2 Implementar el agregado `SolicitudRol` (crear, reenviar, aprobar, rechazar, cancelar), la validación de resumen, link y referencia, y los cuatro eventos sin datos personales. Escribir tests unitarios de cada transición válida e inválida, los límites de longitud, los links rechazados (relativo, `javascript:`, sin host) y el contenido exacto de cada evento. Verificar con `uv run pytest tests/unit`

## 2. identity: persistencia

- [x] 2.1 Crear la migración de `solicitud_rol` con el `CHECK` de estado, el índice único parcial y los de listado (D1), y su modelo. Escribir tests de integración de la migración: ida, vuelta, dos veces y que la base rechaza una segunda pendiente del mismo usuario y rol. Verificar con `uv run pytest tests/integration/test_migrations.py`
- [x] 2.2 Implementar el repositorio de solicitudes (agregar con detección de pendiente existente, buscar, buscar pendiente, pendientes de un usuario, guardar, listar por servicio y para administración, contar pendientes), el bloqueo de la fila del usuario y la elección del stream en el outbox, y sumarlos a la unidad de trabajo y a los fakes. Escribir tests de integración de cada método, los filtros, el orden, el paginado y el stream de cada tipo de evento. Verificar con `uv run pytest tests/integration/test_repositories.py`

## 3. identity: configuración

- [x] 3.1 Leer y validar `SERVICE_CLIENT_<ID>_MANAGED_ROLES` (D5). Escribir tests en `test_settings_clientes`: sin variable, uno y varios roles, repetidos, inválido, `admin` y cliente sin `identity:role_manager`, verificando que el error nombra la variable. Verificar con `uv run pytest tests/unit/test_settings_clientes.py`

## 4. identity: casos de uso

- [x] 4.1 Implementar crear o reenviar, cancelar, consultar y listar para servicios, con el usuario bloqueado (D2). Escribir tests unitarios con fakes: rol no habilitado, usuario inexistente, inactivo o con el rol, reenvío, pendiente de otro servicio, nueva después de rechazada o cancelada, cancelación repetida, ajena y ya decidida. Verificar con `uv run pytest tests/unit`
- [x] 4.2 Implementar la baja de un rol por el servicio (D8). Escribir tests unitarios: rol habilitado y no habilitado (incluido `admin`), asignado con y sin solicitud, que no tiene, usuario inexistente, inactivo y administrador, autor del evento y que no cambia solicitudes. Verificar con `uv run pytest tests/unit`
- [x] 4.3 Implementar aprobar, rechazar, listar, ver y contar pendientes para administradores, con `NoPermitido` (403) y el 409 con el estado actual. Escribir tests unitarios: aprobar, rechazar, usuario que ya tiene el rol, ya decidida, inexistente y los límites de `identity:admin`. Verificar con `uv run pytest tests/unit`
- [x] 4.4 Cambiar `AsignarRol` y `RevocarRol` para recibir `Actor`, aplicar la regla y bloquear al usuario; hacer que `AsignarRol` cierre la pendiente y que `DesactivarUsuario` rechace las pendientes (D7). Ajustar los tests existentes y agregar los de los cruces, incluido que revocar y reactivar no tocan solicitudes. Verificar con `uv run pytest tests/unit`

## 5. identity: API

- [x] 5.1 Implementar el router de servicios `/api/v1/role-requests` (D4) con sus esquemas y errores documentados. Escribir tests de integración: 201, 200 de reenvío, 401, 403 (token de usuario, sin rol de servicio, rol no habilitado), 404, 409, 422 (incluidos campos de más y links), cancelación y consultas propias y ajenas, y el evento publicado. Verificar con `uv run pytest -m integration`
- [x] 5.2 Implementar el router de administración `/api/v1/admin/role-requests` y extender a `identity:admin` los endpoints de usuarios y roles. Escribir tests de integración: filtros, paginado y orden, aprobar, rechazar, 404, 409, token de servicio con `identity:admin`, la tabla de permisos completa de la spec, la renovación de sesión que muestra el rol, el origen no permitido con cookie y Redis caído. Verificar con `uv run pytest -m integration`
- [x] 5.3 Escribir tests de integración de concurrencia con requests simultáneos, repitiendo cada carrera varias veces: dos creaciones, dos decisiones opuestas, aprobación y cancelación, aprobación y asignación directa, creación y asignación directa, aprobación y desactivación, y creación y desactivación. Verificar estado final, rol una sola vez, cantidad de eventos y que no hay interbloqueos, con `uv run pytest -m integration`
- [x] 5.4 Implementar `POST /api/v1/role-revocations` (D4, D8) con sus errores documentados. Escribir tests de integración: 200 con y sin cambio, 401, 403 (token de usuario, sin rol de servicio, rol no habilitado), 404, 422, evento publicado con su autor, renovación de sesión sin el rol y volver a pedirlo; y de concurrencia: dos bajas, baja y aprobación, baja y asignación directa. Verificar con `uv run pytest -m integration`
- [x] 5.5 Extender el test del OpenAPI con los endpoints nuevos, sus respuestas y su seguridad. Verificar con `uv run pytest tests/unit/test_openapi.py`

## 6. identity: interfaz

- [x] 6.1 Implementar `/admin/solicitudes` (D9). Escribir tests del State (pendientes, filtros, paginado, aprobar, rechazar, ya decidida, acciones de un `identity:admin`, sin permiso, sin sesión, identity no disponible) y del render (resumen como texto, detalle en un popup y link del trámite en otra pestaña). Verificar con `uv run pytest tests/unit`
- [x] 6.2 Cambiar `/admin/usuarios`: popup para asignar cualquier rol (servicio y nombre), quitar cada rol, acciones según el actor, estado como botón de activar o desactivar y link con el contador junto a "Filtrar"; aceptar `identity:admin` ahí y en el link de `/cuenta`. Ajustar y agregar tests del State: rol válido, inválido, quitar, acciones sobre cuentas de administradores, cuenta propia, sin activar ni desactivar para `identity:admin`, y contador. Verificar con `uv run pytest tests/unit`
- [x] 6.3 Crear el mockup `docs/mockups/identity/admin-solicitudes.svg` y actualizar `admin-usuarios.svg` y el README de mockups. Verificar que los SVG son XML válido y los enlaces existen

## 7. identity: compose y documentación

- [x] 7.1 Sumar `identity:role_manager` y `SERVICE_CLIENT_CATALOG_MANAGED_ROLES` a `docker-compose.yml` y `.env.example`. Verificar con `docker compose config --quiet` y que `docker compose config` los muestra en identity
- [x] 7.2 Actualizar `services/identity/README.md` (contrato de solicitudes, bajas y eventos, permisos de `identity:admin`, convención `:admin`, cómo habilitar un rol nuevo, que la referencia no lleva datos personales) y el paso de verificación del `README.md`. Verificar que los comandos documentados corren tal cual
- [x] 7.3 Agregar la entrada del change en `docs/bitacora.md`. Verificar que tiene fecha, nombre, etapa, resumen, decisiones y problemas

## 8. Verificación

- [x] 8.1 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar:
  - con el token de servicio de catalog, pedir `event_owner` para el cliente demo responde 201, repetirlo 200 y pedir otro rol 403;
  - como admin, `/admin/usuarios` muestra el contador y `/admin/solicitudes` la solicitud; al aprobarla, el cliente tiene `event_owner` al renovar su sesión, y catalog ve la solicitud `aprobada`;
  - catalog quita `event_owner` a ese cliente: responde 200, el cliente no lo tiene al renovar su sesión y `RolRevocado` indica `svc:catalog`; quitar `admin` responde 403;
  - los eventos están en `identity:events:solicitud_rol`, sin resumen, link ni email;
  - rechazar una, asignar el rol directamente con otra pendiente y desactivar una cuenta con otra dejan los estados de la spec;
  - el admin asigna `identity:admin` desde el popup; esa cuenta aprueba una solicitud común y no puede asignar `admin` ni `payments:admin`, ni tocar la cuenta del admin, ni desactivar cuentas;
  - un cliente no ve las páginas de administración ni solicitudes en `/cuenta`.
- [x] 8.2 Ejecutar `uv run pytest` completo en identity, `uv run ruff check .`, `uv run ruff format --check .`, `openspec validate etapa1-identity-solicitudes-roles --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Sincronizar `service/identity` con `dev` antes de abrir el PR de esta rama.
- Archivar el change y abrir el PR de `feature/identity/etapa1-identity-solicitudes-roles` contra `service/identity`.
- Proponer el change de catalog que valida las condiciones de `event_owner` y pide el rol.
