# Tasks

## 1. identity: dominio

- [ ] 1.1 `Usuario.asignar_rol` quita `customer` al asignar `admin` o `event_owner` y rechaza `customer` si tiene alguno de los dos; `Usuario.revocar_rol` devuelve `customer` al quitar el último; los dos devuelven los eventos del cambio. Tests unitarios de todos los casos, incluidos los roles `<servicio>:<permiso>`

## 2. identity: aplicación

- [ ] 2.1 `AsignarRol`, `RevocarRol`, `AprobarSolicitud` y la baja por servicio persisten todos los cambios de roles y registran todos los eventos en la misma transacción; tests de casos de uso
- [ ] 2.2 Semilla: admin inicial solo con `admin` (y sin `customer` si ya existe) y owner de demo solo con `event_owner`; tests

## 3. identity: infraestructura

- [ ] 3.1 Migración de Alembic que quita `customer` a las cuentas con `admin` o `event_owner`, idempotente; test en `test_migrations.py`

## 4. identity: presentación

- [ ] 4.1 La API traduce el rechazo de `customer` a 409 con su mensaje (OpenAPI incluido); tests de integración de asignar, revocar, aprobar y baja por servicio con roles excluyentes y concurrencia
- [ ] 4.2 Quitar el link "Mis entradas" de `/cuenta` y sus tests

## 5. Documentación

- [ ] 5.1 Actualizar el README (cuentas de demo y recorridos que usan sus roles), `services/identity/README.md` y `docs/bitacora.md`

## 6. Verificación

- [ ] 6.1 ruff, `openspec validate --strict` y tests de identity (unitarios e integración)
- [ ] 6.2 Desde una copia limpia y solo con Docker, `docker compose up --build`; con una base existente, el admin y el owner de demo quedan sin `customer`; asignar `event_owner` a un cliente le quita `customer` y revocarlo se lo devuelve
