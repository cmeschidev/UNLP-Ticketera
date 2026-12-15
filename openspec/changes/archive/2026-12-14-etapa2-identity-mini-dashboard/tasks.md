# Tasks

## 1. Identity: cálculo compartido

- [x] 1.1 Hacer que `db_ok`, `redis_ok` y `chequear` reciban el `Container`. `/health/ready` y sus tests
  siguen igual.
- [x] 1.2 Crear `presentation/estado.py` con `estado_de_identity(container)`. La ruta de estadísticas
  pasa a usarlo, y los tests de `test_api_estadisticas.py` siguen pasando sin cambios. Tests unitarios
  de `estado_de_identity`:
  - todo disponible;
  - con Redis caído (`degradado`, con indicadores);
  - con la base caída (`caido`, sin indicadores).

## 2. Identity: página

- [x] 2.1 Crear `pages/admin_estado.py` con `AdminEstadoState` (`on_load` y `refrescar`) y la página con
  `tarjeta_servicio`. Registrar la ruta `/admin/estado` en `identity.py`. Tests unitarios:
  - con `identity:admin` carga la vista;
  - con `customer`, `no_autorizado`;
  - sin sesión, redirige al login con `next`;
  - "Refrescar" recalcula;
  - la página compila.
- [x] 2.2 En `/admin/usuarios`, sumar el link "Estado del servicio" junto al título y su test.

## 3. Documentación

- [x] 3.1 `services/identity/README.md`: documentar la página `/admin/estado`, quién la ve y cómo se llega.
- [x] 3.2 README raíz, paso 26: el `identity:admin` ve el estado de identity en `/admin/estado` sin acceso
  al panel central.

## 4. Verificación

- [x] 4.1 Correr `ruff check`, `ruff format --check`, los tests de identity (unitarios y de integración) y
  `openspec validate --specs --strict`.
- [x] 4.2 Verificar en Docker desde una copia limpia (worktree), en un proyecto aparte y con los puertos
  corridos:
  1. el admin entra a `/admin/usuarios`, sigue "Estado del servicio" y ve la tarjeta igual que en el
     panel central;
  2. una cuenta con `identity:admin` la ve;
  3. el owner ve "No tenés permiso";
  4. después de registrar una cuenta, "Refrescar" suma uno a los usuarios activos.
- [x] 4.3 Dar de baja el proyecto de verificación y quitar el worktree.
