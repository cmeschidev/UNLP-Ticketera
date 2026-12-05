# Tasks

## 1. catalog

- [x] 1.1 `EventoOut` con `owner_id` y `moneda` (`ARS`, documentada en OpenAPI); `EventoGestionOut` sin cambios. Tests unitarios y de integración del contrato
- [x] 1.2 Migración del owner demo de la semilla, solo sobre los eventos que conservan `o-N`, con downgrade. Tests de migración
- [x] 1.3 README raíz y de catalog: campos nuevos del listado y "Mis eventos" del owner demo con los eventos demo

## 2. Verificación

- [x] 2.1 ruff, `openspec validate --strict` y tests de catalog (unitarios e integración)
