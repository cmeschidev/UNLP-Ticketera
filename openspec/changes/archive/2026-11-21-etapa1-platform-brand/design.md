# Design

## Context

`etapa1-platform-assets` creó `assets/` y su sincronización a cada servicio, con un logo y una
paleta provisorios. El equipo definió la marca tiketeAR, con un logo en JPEG (1376×768, 390 KB)
que mezcla ilustraciones y el texto de la marca, y pidió un tema oscuro.

## Goals / Non-Goals

**Goals:**
- Logo en SVG fiel al original y usable sobre fondo oscuro.
- Una paleta oscura común, coherente con el logo.

**Non-Goals:**
- Renombrar los identificadores internos (`ticketera-*`, base `ticketera`, emails
  `@ticketera.local`, repositorio): no son marca y tocarían todo el monorepo.
- Un modo claro alternativo.

## Decisions

### 1. Vectorizado por color con `vtracer`

Redibujar a mano las ilustraciones no es viable y embeber el JPEG dentro de un SVG no lo hace
vectorial. `vtracer` (trazado por capas de color) sobre el logo recortado reproduce las
ilustraciones, la sombra de las letras y los bordes de los boletos. Se compararon dos
configuraciones renderizadas contra el original y se eligió la de menor peso sin pérdida visible
(320 KB, `color_precision=5`, `layer_difference=32`, `filter_speckle=8`, `path_precision=1`).

### 2. Fondo transparente

En el modo apilado de `vtracer`, la primera capa es un rectángulo azul que cubre todo y la tercera
es el fondo blanco con huecos en la forma del logo. Se reemplazó el rectángulo por esos huecos (la
silueta) y se eliminó el fondo blanco, así el logo queda transparente sin perder el azul interior.

### 3. El JPEG original en `docs/brand/`

Queda versionado como fuente, pero fuera de `assets/`: se sincronizaría y se serviría en cada
interfaz sin usarse, y `assets/README.md` pide solo recursos livianos. `docs/` además no entra en
el contexto de build de Docker.

### 4. Paleta tomada del logo

`--tk-color-primario` es el celeste de "AR" (`#4fa8dc`), `--tk-color-primario-oscuro` el azul
del boleto (`#0d5090`), y los fondos son azul noche (`#0d1117` y `#161b24`). El tema de Radix usa
`accent_color="blue"` y `gray_color="slate"`, que combinan con esos tonos.

## Risks / Trade-offs

- [El SVG pesa 320 KB, mucho más que un logo dibujado] → aceptable: se carga una vez por
  interfaz y queda en la caché del navegador; la sincronización compara 320 KB sin costo
  apreciable.

## Migration Plan

Reemplazo de archivos; los servicios los reciben en la siguiente sincronización. Rollback:
revertir el commit.

## Open Questions

Ninguna.
