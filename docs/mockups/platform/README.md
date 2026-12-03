# Mockups de platform

Pantallas y piezas comunes a todas las interfaces de tiketeAR. Cada archivo es un SVG que se abre en
cualquier visor; los que usan el logo o el fondo los llevan incrustados.

| Pieza | Mockup |
|---|---|
| Menú de usuario en el header, por rol | [menu-usuario.svg](menu-usuario.svg) |
| Propuesta de fondo para las páginas interiores y logo-boleto | [fondo.svg](fondo.svg) |
| Logo-boleto propuesto, en tamaño real | [logo-boleto-propuesta.svg](logo-boleto-propuesta.svg) |

`fondo.svg` y `logo-boleto-propuesta.svg` son propuestas hechas con el skill `formidable`, en consonancia
con la landing de catalog ([../catalog/landing.svg](../catalog/landing.svg)):

- **Fondo:** las páginas interiores dejan la ilustración del logo como papel tapiz y pasan a la base lisa
  `#0d1117` con una trama de boletos de contorno (esquinas redondeadas, muescas y perforación) al 6 %,
  inclinada 12°, y un brillo azul suave bajo el header. La landing no lleva fondo.
- **Logo-boleto:** un solo boleto horizontal con el contorno de las tarjetas de la landing. La ilustración
  enderezada es el póster, una perforación con muescas la separa y "tiketeAR" es el talón. Usa los mismos
  trazos del logo actual (`assets/brand/logo.svg`), recortados, y la misma proporción 1340 × 370.

Las dos se adoptaron con el change `etapa1-platform-fondo-logo`: `assets/brand/logo.svg` es el logo-boleto y
`assets/brand/fondo-boletos.svg` la trama que aplica `.tk-pagina`.
