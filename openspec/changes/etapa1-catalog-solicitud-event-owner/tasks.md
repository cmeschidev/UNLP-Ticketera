# Tasks

## 1. catalog: dominio

- [ ] 1.1 Implementar `TramiteOrganizador` con sus estados y transiciones (D1) y el puerto `CondicionesEventOwner` con `Motivo` (D2). Escribir tests unitarios de cada transición válida e inválida, los estados finales y la decisión que llega antes que la respuesta. Verificar con `uv run pytest tests/unit`

## 2. catalog: persistencia

- [ ] 2.1 Crear la migración de `tramite_organizador` (con el `CHECK` y el índice único parcial) y `evento_procesado`, y sus modelos. Escribir tests de integración: ida, vuelta, una sola cabeza y que la base rechaza un segundo trámite en curso. Verificar con `uv run pytest tests/integration/test_migrations.py`
- [ ] 2.2 Implementar el repositorio (agregar, último de un usuario, buscar, reclamar por enviar, reclamar por consultar y transiciones condicionales, con el evento procesado en la misma transacción) y su fake. Escribir tests de integración de cada método, incluidos dos reclamos simultáneos y transiciones repetidas. Verificar con `uv run pytest -m integration`

## 3. catalog: casos de uso

- [ ] 3.1 Implementar pedir, consultar el propio y ver como administrador, con sus errores. Escribir tests unitarios con fakes: sin trámite, en curso, terminado, ya event owner, condición incumplida (sin insertar) y permisos. Verificar con `uv run pytest tests/unit`
- [ ] 3.2 Implementar la entrega (D3), aplicar una decisión (D4) y la consulta de los que no tienen novedades (D5). Escribir tests unitarios con fakes: cada respuesta de la tabla de D3, backoff, evento repetido, ajeno, de versión desconocida y anterior a la respuesta, y cada estado consultado. Verificar con `uv run pytest tests/unit`

## 4. catalog: infraestructura

- [ ] 4.1 Agregar `httpx`, `tenacity` y `pybreaker` con `uv add`, y las variables de D7 y del cliente de servicio a `settings.py`. Escribir tests de configuración: valores por defecto, URL inválida y sin credenciales. Verificar con `uv run pytest tests/unit` y `uv lock --check`
- [ ] 4.2 Implementar el cliente de identity (crear y consultar) con token de servicio, timeout, reintentos y circuito. Escribir tests con un transporte falso: cada código, timeout, token rechazado, sin token, circuito abierto y contenido exacto del pedido, sin datos personales. Verificar con `uv run pytest tests/unit`
- [ ] 4.3 Implementar el consumidor y las dos tareas, y lanzarlos y detenerlos en el `lifespan`. Escribir tests de integración con Redis y PostgreSQL: evento publicado antes de crear el grupo, repetido, inválido, base caída (sin confirmar), Redis caído y vuelta, y mensaje de otro consumidor reclamado. Verificar con `uv run pytest -m integration`

## 5. catalog: API

- [ ] 5.1 Implementar los tres endpoints (D6) con sus esquemas, errores y OpenAPI. Escribir tests de integración: 201, 401, 403 (token de servicio y roles), 404, 409 (en curso, ya event owner, condiciones), 422 con `user_id`, 503 de la base, origen no permitido con cookie, trámite ajeno y el OpenAPI. Verificar con `uv run pytest -m integration`
- [ ] 5.2 Escribir tests de integración de concurrencia, repitiendo cada carrera: dos pedidos, dos entregas del mismo trámite, entrega y evento de aprobación, y evento y consulta. Verificar estado final y cantidad de pedidos a identity con `uv run pytest -m integration`

## 6. catalog: interfaz

- [ ] 6.1 Implementar `/owner/application` y `/admin/owner-applications/{id}` (D7). Escribir tests del State y del render: cada estado, pedir, condición incumplida, renovar la sesión, sin permiso, sin sesión e identity no disponible. Verificar con `uv run pytest tests/unit`
- [ ] 6.2 Agregar el link al encabezado de `/events`. Escribir tests: cliente, event owner, visitante e identity no disponible. Verificar con `uv run pytest tests/unit`
- [ ] 6.3 Crear los mockups `owner-application.svg` y `admin-owner-application.svg` y actualizar el README de mockups. Verificar que son XML válido y que los enlaces existen

## 7. catalog: compose y documentación

- [ ] 7.1 Agregar las variables de catalog a `docker-compose.yml` y `.env.example`. Verificar con `docker compose config --quiet` y que el secreto es el mismo que el de identity
- [ ] 7.2 Actualizar `services/catalog/README.md` (trámite, estados, contrato con identity y cómo definir las condiciones) y el `README.md`: paso de verificación y, en el de solicitudes de roles, el link real del trámite. Verificar que los comandos corren tal cual
- [ ] 7.3 Agregar la entrada del change en `docs/bitacora.md`. Verificar que tiene fecha, nombre, etapa, resumen, decisiones y problemas

## 8. Verificación

- [ ] 8.1 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar:
  - el cliente demo pide el rol en `/owner/application` y la solicitud aparece en `/admin/solicitudes` de identity; "Abrir el trámite en catalog" lleva al detalle;
  - al aprobarla, el trámite queda aprobado y, al renovar la sesión, el usuario tiene `event_owner` y deja de ver el link del encabezado;
  - al rechazar la de otro usuario, puede volver a pedirlo;
  - con identity detenida, un pedido con un token vigente responde 201 y se envía solo cuando vuelve;
  - con Redis detenido durante la decisión, el trámite termina actualizado cuando vuelve;
  - un cliente no accede al detalle de un trámite.
- [ ] 8.2 Ejecutar `uv run pytest` completo en catalog, `uv run ruff check .`, `uv run ruff format --check .`, `openspec validate etapa1-catalog-solicitud-event-owner --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Antes de empezar: PR #87 de identity en `dev` y `service/catalog` sincronizado con `dev`.
- Archivar el change y abrir el PR de `feature/catalog/etapa1-catalog-solicitud-event-owner` contra `service/catalog`.
- Change de catalog que define las condiciones y los datos del rol.
