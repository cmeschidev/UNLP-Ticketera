# Assets compartidos

Recursos visuales comunes a todas las interfaces de tiketeAR, para que se vean como un único
sistema aunque cada microservicio tenga su propia app Reflex.

| Archivo | Uso en las páginas |
| --- | --- |
| `brand/logo.svg`: el logo-boleto, con la ilustración y la palabra del vectorizado de [`docs/brand/logo-original.jpeg`](../docs/brand/logo-original.jpeg) sobre el contorno de boleto de la landing | `logo_inicio()` de `ticketera-ui`, o `rx.image(src="/shared/brand/logo.svg", class_name="tk-logo")` |
| `brand/favicon.svg` | `rx.el.link(rel="icon", href="/shared/brand/favicon.svg")` en `head_components` |
| `brand/fondo-boletos.svg` (trama de boletos de contorno, transparente, con la opacidad incluida) | fondo de las páginas interiores: lo aplica la clase `tk-pagina` de `ticketera.css`, junto con un brillo azul bajo el header. La landing suma `tk-pagina--landing` y queda con el color liso |
| `styles/ticketera.css` | `rx.App(stylesheets=["/shared/styles/ticketera.css"])` |

## Cómo llegan a cada servicio

Cada servicio llama a `ticketera_assets.sync_shared_assets` desde su `rxconfig.py`, que copia este
directorio a `services/<servicio>/assets/shared/`. Reflex sirve esa carpeta en `/shared/...`.
Detalles en [packages/ticketera-assets](../packages/ticketera-assets/README.md).

## Reglas

- Solo recursos comunes a **todas** las interfaces. Lo propio de un servicio va en
  `services/<servicio>/assets/`, fuera de `shared/`.
- Editar siempre acá, nunca la copia de `services/<servicio>/assets/shared/`: esa carpeta se
  regenera en cada comando de Reflex y está ignorada en git.
- Solo recursos livianos (SVG, CSS, imágenes optimizadas): se comparan byte a byte en cada
  sincronización.
- En el CSS, usar las variables `--tk-*` en lugar de colores sueltos. Las interfaces usan el tema
  oscuro: `rx.App(theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"))`.
