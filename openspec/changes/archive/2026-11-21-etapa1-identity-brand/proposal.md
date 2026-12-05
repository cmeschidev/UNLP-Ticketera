# Proposal

## Why

`etapa1-platform-brand` definió la marca tiketeAR y el tema oscuro en los assets compartidos,
pero la interfaz de identity no los usa: tiene su propia barra con el texto "Ticketera", fondo
claro y colores sueltos. Como identity es la primera pantalla que ve el usuario (login y
registro), tiene que mostrar la misma marca y el mismo tema que el resto de las interfaces.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: interfaz de usuario de identity y
sus mockups. No cambia requerimientos funcionales.

## What Changes

- identity adopta los assets compartidos (`ticketera-assets`): sincronización desde
  `rxconfig.py`, `assets/shared/` ignorado en git y `assets/` copiado en la imagen.
- `rx.App` con la hoja de estilos común, el favicon y el tema oscuro de Radix.
- La barra de las páginas muestra el logo en lugar del texto, y las páginas usan las clases
  comunes (`tk-pagina`, `tk-encabezado`, `tk-link`) en lugar de colores sueltos.
- La marca visible pasa a "tiketeAR": títulos de las páginas, título de Swagger y mockups.
- El Dockerfile deja de precompilar el bytecode (`UV_COMPILE_BYTECODE=0`), como los demás
  servicios, para que el build en paralelo cargue menos la máquina (pregunta abierta de
  `etapa1-catalog-base`).

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
<!-- Ninguna: el cambio es visual y no modifica requisitos de identity (`skip_specs`). El
     requisito de marca y tema está en platform/shared-assets. -->

## Impact

- `services/identity/` (configuración, páginas, app y Dockerfile), `uv.lock` y
  `docs/mockups/identity/`. La API no cambia, salvo el título de Swagger.
- **Rollback:** revertir el commit del change.
