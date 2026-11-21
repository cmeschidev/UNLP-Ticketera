# Proposal

## Why

El producto pasa a llamarse **tiketeAR**, con un logo propio (`logo.jpeg`, provisto por el
equipo), y las interfaces van a usar un tema oscuro. Los assets compartidos de
`etapa1-platform-assets` tienen todavía un logo provisorio, la marca "Ticketera" y una paleta
clara, así que hay que reemplazarlos para que todas las interfaces muestren la marca nueva.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: es la identidad visual de las
interfaces de usuario y de sus mockups. No cambia requerimientos funcionales.

## What Changes

- `assets/brand/logo.svg`: el logo de tiketeAR, vectorizado del original con fondo transparente,
  para que se vea sobre el tema oscuro. El original queda en `docs/brand/logo-original.jpeg`
  (fuera de los assets que se sincronizan y se sirven, por su tamaño).
- `assets/brand/favicon.svg`: el boleto azul con "AR", legible en 16 px.
- `assets/styles/ticketera.css`: paleta oscura tomada del logo (azul del boleto, celeste de "AR"
  y azul noche de la sombra), `color-scheme: dark` y clases comunes (`tk-pagina`,
  `tk-encabezado`, `tk-logo`, `tk-tarjeta`, `tk-link`).
- Convención: las interfaces usan el tema oscuro de Radix
  (`rx.theme(appearance="dark", accent_color="blue", gray_color="slate")`).
- La marca visible pasa a ser "tiketeAR" en el `README.md` (con el logo), en
  `assets/README.md` y en los READMEs de los paquetes. Los nombres internos (`ticketera-*`, la
  base `ticketera`, el repositorio) no cambian.

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `platform/shared-assets`: se agrega el requisito de la marca tiketeAR y el tema oscuro común.

## Impact

- Archivos de `assets/`, `docs/brand/`, `README.md` y READMEs de los paquetes. Sin cambios de
  código ni de API.
- Cada interfaz adopta el tema y la marca en su propio change o rama (identity en
  `etapa1-identity-brand`; catalog, sales y payments en sus ramas base).
- **Rollback:** revertir el commit; los servicios vuelven a recibir los assets anteriores en la
  siguiente sincronización.
