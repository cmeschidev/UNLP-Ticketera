# Spec Delta

## ADDED Requirements

### Requirement: Fondo común de las páginas
Los assets compartidos SHALL incluir `brand/fondo.svg`, el boleto ilustrado del logo (sin las
letras de la marca) con fondo transparente, y la clase `tk-pagina` de `styles/ticketera.css`
SHALL usarlo como fondo repetido de las páginas, cubierto por una capa del color de fondo del
tema para que el contenido se lea sin esfuerzo. La ruta del fondo en el CSS MUST ser absoluta
(`/shared/brand/fondo.svg`), porque Reflex incorpora la hoja de estilos a sus estilos globales.

#### Scenario: Fondo en una interfaz
- **GIVEN** una interfaz que usa los assets compartidos y la clase `tk-pagina`
- **WHEN** se abre una de sus páginas
- **THEN** detrás del contenido se ve el boleto ilustrado repetido y atenuado, y
  `/shared/brand/fondo.svg` responde con el mismo contenido que `assets/brand/fondo.svg`

#### Scenario: Fondo transparente
- **WHEN** se dibuja `brand/fondo.svg` sobre un color
- **THEN** solo se ve el boleto: el resto del recuadro es transparente
