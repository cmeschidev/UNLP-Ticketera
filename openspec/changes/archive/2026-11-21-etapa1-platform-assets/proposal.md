# Proposal

## Why

Cada microservicio tiene su propia interfaz Reflex (identity en `:3001`, y en este paso se suman
catalog, sales y payments), pero el usuario las recorre como un único sistema: el logo, el
favicon y los colores tienen que ser los mismos en todas. Hoy no hay un lugar para esos
recursos, y copiarlos a mano en cada servicio haría que se desincronicen. Hace falta un
directorio de assets compartido en la raíz y un mecanismo que lo lleve a cada interfaz, tanto en
desarrollo como en la imagen Docker, antes de crear los esqueletos de los servicios nuevos.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`. Es infraestructura de soporte
para las interfaces de usuario de los servicios (y sus mockups); no cubre un requerimiento
funcional por sí mismo.

## What Changes

- Nuevo directorio `assets/` en la raíz del monorepo, con la identidad visual común:
  `brand/logo.svg`, `brand/favicon.svg` y `styles/ticketera.css` (variables CSS de colores y
  tipografía), y un `README.md` con las reglas de uso.
- Nuevo paquete compartido `packages/ticketera-assets/` (módulo `ticketera_assets`) con
  `sync_shared_assets(service_dir)`: copia `assets/` de la raíz a `<servicio>/assets/shared/`
  (que Reflex sirve en `/shared/...`). Es idempotente: solo escribe los archivos que cambiaron y
  borra los que ya no existen en el origen, así no dispara recargas innecesarias en desarrollo.
- Convención: cada servicio llama a `sync_shared_assets` desde su `rxconfig.py` (que Reflex
  ejecuta en cada comando: `run`, `export`, `db ...`), ignora `assets/shared/` en git y copia
  `assets/` en su imagen Docker. Así los recursos llegan igual con `uv run reflex run` y en el
  build.
- `README.md` de la raíz: el directorio `assets/` en la estructura del monorepo y una sección
  de cómo usar los assets compartidos.

## Capabilities

### New Capabilities
- `platform/shared-assets`: directorio de recursos visuales comunes a todas las interfaces y su
  sincronización a cada servicio.

### Modified Capabilities
<!-- Ninguna: no cambian requisitos existentes. -->

## Impact

- Código nuevo: `assets/`, `packages/ticketera-assets/` y su entrada en `uv.lock`.
- Sin cambios en los contenedores existentes: `identity` no adopta todavía los assets
  compartidos (se hará en un change de identity); los servicios nuevos los usan desde su
  esqueleto (`etapa1-catalog-base`, `etapa1-sales-base`, `etapa1-payments-base`).
- `.dockerignore` no excluye `assets/`, así que el contexto de build ya lo incluye.
- **Rollback:** revertir el commit del change. Ningún servicio en `main` depende todavía del
  paquete, y los datos no se ven afectados (no hay migraciones ni volúmenes).
