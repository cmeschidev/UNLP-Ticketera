# Design

## Context

identity (`etapa1-identity-auth`) se creó antes que los assets compartidos. Sus páginas usan
`pagina()` y `barra()` de `presentation/pages/common.py`, con colores fijos (`#1f2937`,
`#f4f5f7`, `#93c5fd`). Los servicios nuevos ya siguen la convención de `ticketera-assets`.

## Goals / Non-Goals

**Goals:**
- Misma marca, logo, favicon y tema oscuro que las demás interfaces.

**Non-Goals:**
- Cambiar el flujo o el contenido de las páginas de identity.
- Renombrar identificadores internos (emails demo `@ticketera.local`, base `ticketera`).

## Decisions

### 1. Seguir la convención de `ticketera-assets`

identity se configura igual que catalog, sales y payments (dependencia, `rxconfig.py`,
`.gitignore` y Dockerfile), así todas las interfaces reciben los assets de la misma forma.

### 2. Clases comunes en `common.py`

`barra()` pasa a ser un `rx.el.header` con la clase `tk-encabezado` y el logo, y `pagina()` usa
`tk-pagina`. Los componentes de Radix (tarjetas, botones, tablas, callouts) toman el tema oscuro
de `rx.theme(appearance="dark")` sin cambios en cada página.

### 3. Sin bytecode precompilado

Ya que el change toca el Dockerfile, se aplica la misma decisión que en los servicios nuevos
(`UV_COMPILE_BYTECODE=0`). Con eso ninguna imagen compila bytecode durante el build; igual queda
documentada en el README la alternativa de construir las imágenes de a una.

## Risks / Trade-offs

Ninguno relevante: es un cambio visual cubierto por los tests existentes y verificado en el
navegador.

## Migration Plan

Sin migración. Rollback: revertir el commit.

## Open Questions

Ninguna.
