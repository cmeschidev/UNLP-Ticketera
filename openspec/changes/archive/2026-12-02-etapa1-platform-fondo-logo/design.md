# Design

## Context

Los assets compartidos viven en `assets/` y `ticketera-assets` los copia a cada servicio, que los
sirve en `/shared/...`. Todas las páginas envuelven su contenido en `.tk-pagina`, y el header usa
`brand/logo.svg` con la clase `tk-logo` (44 px de alto). Las propuestas visuales están en
`docs/mockups/platform/fondo.svg` y `docs/mockups/platform/logo-boleto-propuesta.svg`.

Afecta solo a platform (assets compartidos) y a una página de catalog. No hay agregados, eventos de
dominio, contratos, endpoints, roles, caché ni concurrencia involucrados.

## Goals / Non-Goals

**Goals:**
- Un fondo de marca que acompañe sin competir con el contenido, en consonancia con la landing.
- Un logo con el mismo contorno de boleto que las tarjetas de la landing.

**Non-Goals:**
- Redibujar la ilustración o la tipografía del logo.
- Cambiar el favicon.
- Implementar la landing (`etapa1-catalog-landing`): este change solo le quita el fondo a `/events`.

## Decisions

- **Trama como SVG de baldosa con la opacidad incluida.** `fondo-boletos.svg` es una baldosa de
  420 × 340 con cuatro boletos de contorno (trazo de 1,5 px, blanco al 6 %), inclinados 12°. Llevar
  la opacidad en el archivo evita la capa de color encima que necesitaba la ilustración. Contra la
  base queda en 1,13:1: no afecta el contraste del texto, que va sobre superficies.
- **Brillo con CSS**, no con imagen: un `radial-gradient` del celeste al 13 % arriba, fijo como la trama.
- **Landing por modificador**, `tk-pagina--landing`, para no duplicar el resto de `.tk-pagina`.
- **Accesibilidad:** con `prefers-reduced-transparency: reduce` y en `@media print` se usa solo la base.
- **Logo con los trazos actuales.** El archivo nuevo define el logo actual una vez en `<defs>` y lo
  usa dos veces recortado: la zona ilustrada, girada +12° para enderezarla, como póster, y la zona de
  letras como talón, sobre el mismo azul (`#0d5090`). Se genera desde el mockup ya revisado.
- **Alternativa descartada:** mantener la ilustración del fondo con más atenuación. Seguía
  compitiendo con las fotos de la landing y con los colores de los talones.

## Risks / Trade-offs

- Al enderezar la ilustración, sus bordes quedan rectos donde antes seguían la inclinación del
  boleto: se ve un corte recto sobre las figuras en los costados del póster.
- El logo pesa lo mismo que el actual (unos 330 KB), porque reutiliza sus trazos.
- En pantallas de bajo contraste la trama puede no verse; es aceptable, porque es decorativa.

## Despliegue

No cambia `docker-compose.yml`: los assets se sincronizan al construir y arrancar cada servicio.
Para verlo, se reconstruyen las imágenes de las interfaces.
