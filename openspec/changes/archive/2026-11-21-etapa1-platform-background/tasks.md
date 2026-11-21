# Tasks

Microservicio: `platform` (Etapa I). Branch: `feature/platform/etapa1-platform-background`, desde
`feature/platform/etapa1-platform-brand`.

## 1. Fondo

- [x] 1.1 Recortar y vectorizar el boleto ilustrado del logo original, quitar el fondo blanco y armar el mosaico en `assets/brand/fondo.svg`; verificar que es XML válido y renderizarlo sobre el fondo oscuro con una tarjeta de contenido encima
- [x] 1.2 Aplicar el fondo en la clase `tk-pagina` de `ticketera.css` (ruta absoluta, capa de atenuación, fijo al hacer scroll) y documentarlo en `assets/README.md`

## 2. Verificación

- [x] 2.1 Construir las imágenes de los cuatro servicios, levantar el sistema desde una copia limpia y verificar que `/shared/brand/fondo.svg` es idéntico al asset en `:3001` a `:3004`, que el CSS compilado de cada interfaz incluye el fondo y que se ve en el navegador
- [x] 2.2 Ejecutar `openspec validate etapa1-platform-background --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Abrir el PR de `feature/platform/etapa1-platform-background` contra `service/platform`.
