# Spec Delta

## MODIFIED Requirements

### Requirement: Marca tiketeAR y tema oscuro
Los assets compartidos SHALL tener la identidad visual de tiketeAR: el logo-boleto con fondo
transparente (`brand/logo.svg`, proporción 1340 × 370), un favicon propio (`brand/favicon.svg`) y una
hoja de estilos de tema oscuro (`styles/ticketera.css`) con los colores del logo como variables
`--tk-*`. Las interfaces SHALL usar el tema oscuro de Radix (`appearance="dark"`) y mostrar la marca
"tiketeAR" en sus títulos y en su encabezado.

#### Scenario: Logo sobre fondo oscuro
- **WHEN** se dibuja `brand/logo.svg` sobre un fondo oscuro
- **THEN** no aparece un recuadro blanco alrededor: el fondo del logo es transparente

#### Scenario: Logo-boleto en el header
- **GIVEN** el header de cualquier interfaz, con el logo a 44 px de alto
- **WHEN** se abre una de sus páginas
- **THEN** el logo se ve como un solo boleto con el contorno de las tarjetas de la landing
  (esquinas redondeadas y una perforación con muescas): la ilustración del logo original, enderezada,
  a la izquierda como póster y "tiketeAR" a la derecha como talón, con las imágenes y la tipografía
  del original, y ocupa el mismo ancho que el logo anterior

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

### Requirement: Fondo común de las páginas
Los assets compartidos SHALL incluir `brand/fondo-boletos.svg`, una trama transparente de boletos de
contorno en trazo tenue, y la clase `tk-pagina` de `styles/ticketera.css` SHALL usar como fondo la base
`--tk-color-fondo`, un brillo azul bajo el header y esa trama repetida y fija. La clase
`tk-pagina--landing` SHALL dejar solo la base. La ruta de la trama MUST ser absoluta
(`/shared/brand/fondo-boletos.svg`), porque Reflex incorpora la hoja a sus estilos globales.

#### Scenario: Fondo en una interfaz
- **GIVEN** una interfaz que usa los assets compartidos y la clase `tk-pagina`
- **WHEN** se abre una de sus páginas
- **THEN** detrás del contenido se ve la trama de boletos sobre la base lisa, con el brillo bajo el
  header, y `/shared/brand/fondo-boletos.svg` responde con el mismo contenido que
  `assets/brand/fondo-boletos.svg`

#### Scenario: Landing sin fondo
- **GIVEN** la página `/events` de catalog, con las clases `tk-pagina` y `tk-pagina--landing`
- **WHEN** se abre
- **THEN** el fondo es solo el color de base, sin trama ni brillo

#### Scenario: Transparencia reducida
- **GIVEN** un navegador con `prefers-reduced-transparency: reduce`, o la página impresa
- **WHEN** se abre una página con `tk-pagina`
- **THEN** el fondo es solo el color de base, sin trama ni brillo

#### Scenario: Fondo transparente
- **WHEN** se dibuja `brand/fondo-boletos.svg` sobre un color
- **THEN** solo se ven los contornos de los boletos: el resto de la baldosa es transparente
