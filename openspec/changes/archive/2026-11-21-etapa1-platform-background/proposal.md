# Proposal

## Why

Con el tema oscuro de `etapa1-platform-brand`, las páginas de todas las interfaces tienen un
fondo liso. El equipo pidió usar las ilustraciones del logo (el boleto con los dibujos, sin las
letras) como fondo común, para reforzar la identidad de tiketeAR en todas las pantallas.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: identidad visual de las interfaces
de usuario. No cambia requerimientos funcionales.

## What Changes

- Nuevo asset `assets/brand/fondo.svg`: el boleto ilustrado del logo, vectorizado del original
  con fondo transparente, girado y con espacio alrededor para repetirse como papel tapiz.
- La clase `tk-pagina` de `ticketera.css` lo aplica como fondo repetido, fijo al hacer scroll y
  apagado con una capa del color de fondo para no competir con el contenido.
- `assets/README.md` documenta el asset.

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `platform/shared-assets`: se agrega el requisito del fondo común de las páginas.

## Impact

- Solo `assets/`. Las cuatro interfaces ya usan `tk-pagina`, así que toman el fondo sin cambios
  en su código.
- **Rollback:** revertir el commit; las páginas vuelven al fondo liso.
