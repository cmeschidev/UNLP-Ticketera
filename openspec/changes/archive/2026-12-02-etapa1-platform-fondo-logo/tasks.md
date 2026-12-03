# Tasks

## 1. platform: assets compartidos

- [x] 1.1 Generar `assets/brand/fondo-boletos.svg` (baldosa de 420 × 340, boletos de contorno al 6 %, inclinados 12°, transparente) y quitar `assets/brand/fondo.svg`; test en `ticketera-assets` que verifique la baldosa transparente y que `fondo.svg` ya no está
- [x] 1.2 Reemplazar `assets/brand/logo.svg` por el logo-boleto (desde `docs/mockups/platform/logo-boleto-propuesta.svg`), con proporción 1340 × 370 y fondo transparente; test que verifique el `viewBox` y la ausencia de un rectángulo de fondo
- [x] 1.3 En `assets/styles/ticketera.css`: `.tk-pagina` con base, brillo y trama fija con ruta absoluta; `.tk-pagina--landing` solo con la base; base lisa con `prefers-reduced-transparency: reduce` y en `@media print`; test que verifique esas reglas
- [x] 1.4 Actualizar `assets/README.md` (tabla de archivos)

## 2. catalog: landing

- [x] 2.1 Sumar `tk-pagina--landing` a la página `/events`, con su test de página

## 3. Documentación

- [x] 3.1 Actualizar `docs/mockups/platform/README.md` (las propuestas se adoptan) y sumar la entrada del change a `docs/bitacora.md`

## 4. Verificación

- [x] 4.1 ruff, `openspec validate --strict` y tests de `ticketera-assets`, `ticketera-ui` y catalog
- [x] 4.2 Desde una copia limpia y solo con Docker, `docker compose up --build` levanta el sistema; en el navegador, las páginas interiores muestran la trama y el brillo, `/events` el fondo liso y todos los headers el logo-boleto
