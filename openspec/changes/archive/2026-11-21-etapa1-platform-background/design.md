# Design

## Context

`etapa1-platform-brand` dejó el logo vectorizado y el tema oscuro. El logo original
(`docs/brand/logo-original.jpeg`) tiene dos partes: el boleto con las ilustraciones y el boleto
con las letras "tiketeAR". Todas las interfaces envuelven sus páginas en un contenedor con la
clase `tk-pagina`.

## Goals / Non-Goals

**Goals:**
- Un fondo con las ilustraciones del logo, común a todas las interfaces, que no dificulte leer.

**Non-Goals:**
- Fondos distintos por servicio o por página.

## Decisions

### 1. Vectorizar solo el boleto ilustrado

Se recortó del original la parte de las ilustraciones y se vectorizó con `vtracer`, con la misma
configuración que el logo. El fondo blanco se quitó igual que en el logo: la capa que cubre todo
se reemplazó por la silueta y se eliminó la capa blanca de fondo.

### 2. Papel tapiz atenuado en lugar de una imagen única

Una sola imagen estirada a todo el ancho deforma o recorta el boleto según el tamaño de la
pantalla. El mosaico (el boleto girado -8° al 78 % dentro de un recuadro de 560×420 px, con
aire alrededor) se repite igual en cualquier pantalla. Encima va una capa del color de fondo al
86 % de opacidad, que se probó renderizada con una tarjeta de contenido encima. Queda fijo
(`background-attachment: fixed`) para que no se mueva con el scroll.

### 3. En la clase común, no en cada servicio

Como todas las páginas usan `tk-pagina`, el fondo se define una sola vez en `ticketera.css` y
llega a las cuatro interfaces con la sincronización de assets, sin cambios en su código.

## Risks / Trade-offs

- [El SVG pesa 284 KB] → se descarga una vez por interfaz y queda en la caché del navegador.

## Migration Plan

Sin migración. Rollback: revertir el commit.

## Open Questions

Ninguna.
