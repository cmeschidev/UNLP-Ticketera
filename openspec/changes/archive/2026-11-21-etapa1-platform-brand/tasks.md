# Tasks

Microservicio: `platform` (Etapa I). Branch: `feature/platform/etapa1-platform-brand`, desde
`feature/platform/etapa1-platform-assets`.

## 1. Logo y favicon

- [x] 1.1 Vectorizar el logo original con `vtracer`, quitar el fondo blanco y guardarlo en `assets/brand/logo.svg`; mover el original a `docs/brand/logo-original.jpeg`; verificar renderizando el SVG sobre fondo oscuro y comparándolo con el original
- [x] 1.2 Crear el favicon (boleto azul con "AR"); verificar que los SVG son XML válido

## 2. Tema oscuro y marca

- [x] 2.1 Reescribir `assets/styles/ticketera.css` con la paleta oscura, `color-scheme: dark` y las clases comunes; documentar el tema de Radix en `assets/README.md`
- [x] 2.2 Cambiar la marca visible a "tiketeAR" en `README.md` (con el logo), `assets/README.md` y los READMEs y docstrings de los paquetes

## 3. Verificación

- [x] 3.1 Ejecutar `uv run pytest` en `ticketera-assets`; verificar que pasa
- [x] 3.2 Con las interfaces que adoptan la marca (identity, catalog, sales y payments) levantadas desde una copia limpia, verificar que sirven el logo, el favicon y el CSS nuevos, que dicen "tiketeAR" y usan el tema oscuro, y probarlas en el navegador
- [x] 3.3 Ejecutar `openspec validate etapa1-platform-brand --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Abrir el PR de `feature/platform/etapa1-platform-brand` contra `service/platform`.
