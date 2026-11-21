# Spec Delta

## ADDED Requirements

### Requirement: Marca tiketeAR y tema oscuro
Los assets compartidos SHALL tener la identidad visual de tiketeAR: el logo vectorizado del
original con fondo transparente (`brand/logo.svg`), un favicon propio (`brand/favicon.svg`) y una
hoja de estilos de tema oscuro (`styles/ticketera.css`) con los colores del logo como variables
`--tk-*`. Las interfaces que usan los assets compartidos SHALL usar el tema oscuro de Radix
(`appearance="dark"`) y mostrar la marca "tiketeAR" en sus títulos y en su encabezado.

#### Scenario: Logo sobre fondo oscuro
- **WHEN** se dibuja `brand/logo.svg` sobre un fondo oscuro
- **THEN** no aparece un recuadro blanco alrededor: el fondo del logo es transparente

#### Scenario: Paleta oscura
- **WHEN** una página incluye `styles/ticketera.css`
- **THEN** declara `color-scheme: dark` y las variables `--tk-color-fondo`,
  `--tk-color-superficie`, `--tk-color-texto` y `--tk-color-primario` con los colores del tema
  oscuro

#### Scenario: Marca en una interfaz
- **GIVEN** una interfaz que usa los assets compartidos
- **WHEN** se abre cualquiera de sus páginas
- **THEN** el título de la pestaña dice "tiketeAR", el encabezado muestra el logo y la página usa
  el tema oscuro
