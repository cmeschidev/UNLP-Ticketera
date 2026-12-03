# Proposal

## Why

El fondo de las páginas es hoy la ilustración del boleto del logo repetida como papel tapiz. Con
la landing de catalog, que muestra fotos de los eventos sobre boletos de colores, esa ilustración
compite con el contenido y confunde. Además, el logo combina un boleto inclinado y una caja de
esquinas cóncavas que no siguen el contorno de boleto que usa ahora la interfaz. Las propuestas
están en `docs/mockups/platform/fondo.svg` y `docs/mockups/platform/logo-boleto-propuesta.svg`.

Pertenece a la Etapa I: es parte de la identidad visual y de los mockups de las interfaces, sin
requisitos funcionales nuevos de `docs/requerimientos.pdf`.

## What Changes

- **Fondo de las páginas interiores:** `.tk-pagina` deja la ilustración y usa la base lisa
  `--tk-color-fondo`, un brillo azul suave bajo el header y una trama nueva,
  `brand/fondo-boletos.svg`, con el contorno de los boletos de la landing al 6 % e inclinada 12°.
  Con `prefers-reduced-transparency: reduce` y al imprimir queda solo la base lisa.
- **Landing sin fondo:** nueva clase `tk-pagina--landing`, que deja solo el color de fondo. La usa
  `/events` de catalog.
- **Logo-boleto:** `brand/logo.svg` pasa a ser un solo boleto horizontal con el contorno de la
  landing: la ilustración enderezada es el póster, una perforación con muescas la separa y
  "tiketeAR" es el talón. Reutiliza los trazos del logo actual y conserva la proporción 1340 × 370,
  así que el header no cambia de tamaño.
- **Se quita** `brand/fondo.svg`, que deja de usarse.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `platform/shared-assets`: cambian "Marca tiketeAR y tema oscuro" (el logo es el logo-boleto) y
  "Fondo común de las páginas" (trama de boletos, brillo, base lisa en la landing y sin
  transparencia).

## Impact

- `assets/brand/` (logo nuevo, `fondo-boletos.svg` nuevo, sin `fondo.svg`), `assets/styles/ticketera.css`
  y `assets/README.md`.
- catalog: `/events` suma la clase `tk-pagina--landing`.
- Todas las interfaces toman el cambio al sincronizar los assets compartidos; no cambian rutas,
  APIs, contenedores ni datos.
- **Rollback:** revertir el commit del change. Los assets se sincronizan en cada arranque de Reflex,
  así que alcanza con reconstruir las imágenes.
