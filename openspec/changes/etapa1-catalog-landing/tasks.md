# Tasks

## 1. catalog: dominio

- [x] 1.1 `TipoEvento` (seis valores) y los atributos `tipo`, `imagen_hero` e `imagen_tile` de `Evento`, con `_validar_ruta_imagen` (solo rutas relativas permitidas; rechaza URLs, `/`, `\` y `..`); `DatosEdicionEvento` y `crear_borrador` suman `tipo`. Tests unitarios de rutas válidas e inválidas y de tipos fuera de la lista
- [x] 1.2 `validar_publicacion` rechaza un evento sin tipo con `PublicacionInvalida("tipo", "Elegí el tipo del evento antes de publicarlo")`; tests unitarios

## 2. catalog: aplicación

- [x] 2.1 `FiltroEventos` y `ListarEventos` con `texto`, `desde` y `hasta` (texto normalizado, `desde > hasta` da `FiltroInvalido`); el alta y la edición pasan `tipo`. Tests con el repositorio falso

## 3. catalog: infraestructura

- [x] 3.1 Migración de las columnas `tipo` (con `CHECK`), `imagen_hero` e `imagen_tile`, y `EventoRow` actualizado; test en `test_migrations.py` (upgrade y downgrade)
- [x] 3.2 `RepositorioEventosSQL.listar_publicados` con filtro: `ILIKE` en nombre o lugar con comodines escapados, rango de fechas inclusivo y total con el mismo filtro; mapeo de los campos nuevos. Tests de integración con testcontainers, incluidos `%`, comillas e intentos de inyección
- [x] 3.3 Imágenes de demo: recortar las seis fotos del mockup (hero 960×540 y tile 600×750) en `services/catalog/assets/eventos/`, con un README de autor, licencia, origen y procedimiento de recorte; respaldos `hero-respaldo.svg` y `poster-respaldo.svg` en `assets/eventos/`; borrar las ilustraciones por palabra clave que quedan sin uso
- [x] 3.4 Migración de semilla: tipo e imágenes de `e-1` a `e-6`, fechas de `e-1` (21/12) y `e-2` (23/12), y `e-7` (electrónica, 26/12), `e-8` (folk, 27/12) y `e-9` (danza, 30/12) con sus sectores; todos los demo después del 20/12, idempotente; tests de la semilla (nueve eventos, todos los tipos, sin duplicados al reaplicar)

## 4. catalog: presentación (API)

- [x] 4.1 `GET /api/v1/events` con `q`, `desde` y `hasta` (422 con su detalle, OpenAPI incluido) y `EventoOut` con `tipo`, `imagen_hero` e `imagen_tile`. Tests unitarios y de integración: filtros solos y combinados, paginación, sin resultados, inválidos, consultas repetidas y simultáneas, evento sin campos nuevos
- [x] 4.2 `EventoGestionIn` y `EventoGestionOut` con `tipo`; `imagen_*` en el cuerpo da 422; publicar sin tipo da 409 con `campo` `tipo`. Tests de la API de gestión

## 5. catalog: presentación (páginas)

- [x] 5.1 Estilos del boleto, del hero, de las filas y del buscador en `assets/styles/ticketera.css`, con las clases `tk-boleto--<tipo>` y `tk-boleto--marca`; `colores_tipo.py` con color y etiqueta por tipo y un test de contraste (10:1 el texto principal y 7:1 el secundario)
- [x] 5.2 `EventosState`: lectura de `q`, `desde` y `hasta` de la URL, reloj `ahora()` del contenedor, hero, "Este fin de semana", "Esta semana", "Próximos eventos" con "Ver más eventos", y los estados vacío, sin resultados, búsqueda inválida y no disponible. Tests unitarios con reloj fijo y caso de uso falso (incluido el domingo y los eventos pasados)
- [x] 5.3 Componentes: buscador en el encabezado (formulario GET), hero, filas desplazables, grilla y `boleto()` con link al evento en sales, imágenes de respaldo y `alt`. Tests de render: texto hostil escapado en la tarjeta, el hero y el buscador; encabezado con el menú compartido; sin fondo de boletos
- [x] 5.4 Formulario del organizador: selector "Tipo de evento" obligatorio con las seis opciones en español, error por campo, y el mensaje del tipo al publicar un borrador sin tipo; el detalle muestra el tipo. Tests de `test_pages_owner_events.py`

## 6. Documentación

- [x] 6.1 Agregar a `docs/mockups/catalog/landing.svg` los estados sin resultados y sin eventos, y actualizar `docs/mockups/catalog/README.md`
- [x] 6.2 Actualizar el README raíz (recorrido de la landing y búsqueda), `services/catalog/README.md` (API, tipo e imágenes), `.scratch/catalog-landing/spec.md` (estado) y `docs/bitacora.md`

## 7. Verificación

- [x] 7.1 ruff, `openspec validate --strict` y tests de catalog (unitarios e integración); tests de sales que leen el catálogo
- [ ] 7.2 Desde una copia limpia y solo con Docker, `docker compose up --build`; en el navegador, `/events` muestra el hero con fotos, las filas y la grilla de boletos con los colores de cada tipo; buscar "jazz" y un rango de fechas filtra; "Ver más eventos" carga más; el owner no puede publicar un borrador sin tipo; sales sigue listando y vendiendo los eventos
