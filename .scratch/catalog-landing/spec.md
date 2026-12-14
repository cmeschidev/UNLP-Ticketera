# Spec: landing de eventos de catalog

Status: done

Etapa I (mejora de la interfaz pública de catalog). Surge de una entrevista con `/grill-me` del
2026-11-23. Se implementa después de que se archive `etapa1-catalog-listar-eventos`, en coordinación
con quien lo lleva adelante.

## Problem Statement

La página pública de eventos de catalog (`/events`) es un listado funcional pero plano: no invita a
explorar, no tiene buscador y los eventos no tienen imágenes. Una persona que entra a tiketeAR espera
una portada como la de cualquier ticketera moderna, donde se vean los eventos con su imagen, se
destaque lo que viene y se pueda buscar por nombre, lugar o fecha.

## Solution

`/events` se convierte en la landing pública del catálogo, con la identidad de tiketeAR y la
estructura de las portadas de ticketeras modernas (se tomó como referencia la home de Passline, solo
por su estructura). Arriba, un header con el buscador; debajo, un hero con las imágenes de los
próximos eventos; después, filas con los eventos de este fin de semana y de esta semana, y la grilla
de próximos eventos con un botón para ver más. Cada evento puede tener dos imágenes, una horizontal
para el hero y un póster vertical para las tarjetas, y si le falta alguna se usa una imagen de
respaldo. La página funciona sin sesión.

## User Stories

1. Como visitante, quiero que la portada del catálogo me muestre los próximos eventos con imágenes atractivas, para tener ganas de explorar.
2. Como visitante, quiero entrar a la raíz de catalog y llegar directamente a la landing, para no pasar por una página de sesión que no me sirve.
3. Como visitante, quiero un buscador siempre visible en el header, para buscar en cualquier momento.
4. Como visitante, quiero buscar eventos por un texto que coincida con el nombre del evento o con el lugar, para encontrar lo que me interesa.
5. Como visitante, quiero filtrar por un rango de fechas, para ver qué hay en los días que tengo libres.
6. Como visitante, quiero combinar el texto y las fechas, para acotar la búsqueda.
7. Como visitante, quiero un mensaje claro cuando la búsqueda no tiene resultados, para saber que no hay eventos que coincidan.
8. Como visitante, quiero ver en el hero las imágenes de los próximos eventos, con su nombre, su fecha y un acceso al evento, para conocer lo que viene.
9. Como visitante, quiero que el hero muestre una imagen de marca cuando ningún evento próximo tiene imagen de hero, para que la portada nunca quede vacía.
10. Como visitante, quiero una fila con los eventos de este fin de semana, para decidir rápido qué hacer.
11. Como visitante, quiero una fila con los eventos de esta semana, para planificar los próximos días.
12. Como visitante, quiero una grilla con los próximos eventos ordenados por fecha, para recorrer toda la oferta.
13. Como visitante, quiero un botón "Ver más eventos" al final de la grilla, para cargar más sin perder lo que ya vi.
14. Como visitante, quiero que cada tarjeta muestre el póster del evento, el lugar, el nombre, la fecha bien visible, la hora, el precio desde y el tipo de evento, para decidir sin abrir el evento.
15. Como visitante, quiero que una tarjeta sin póster muestre una imagen de respaldo, para que la grilla se vea prolija.
16. Como visitante, quiero que la landing se vea bien en el celular, para usarla desde cualquier lado.
17. Como visitante, quiero que la landing tenga la marca y el tema oscuro de tiketeAR, para reconocer el sitio.
18. Como visitante, con o sin sesión, quiero tener en el header el menú de usuario compartido, como en el resto de las interfaces.
19. Como event owner, quiero que mi evento pueda tener una imagen horizontal para el hero y un póster para las tarjetas, para mostrarlo bien en la portada.
20. Como integrante del equipo, quiero que las imágenes sean rutas dentro de los assets de catalog y nunca URLs externas, para que el sistema levante sin depender de servicios de terceros y sin riesgos.
21. Como integrante del equipo, quiero que los eventos de demo traigan sus imágenes, para que la landing se vea completa apenas se levanta el sistema.
22. Como integrante del equipo, quiero que las imágenes usadas sean de bancos con licencia libre y queden registradas con su origen, para no usar material con derechos de terceros.
23. Como integrante del equipo, quiero un mockup de la landing antes de implementarla, para acordar el diseño y cumplir el entregable de mockups.
24. Como cliente de la API, quiero filtrar `GET /api/v1/events` por texto y por rango de fechas y recibir las rutas de las imágenes y el tipo de evento, para construir otras interfaces sobre el mismo catálogo.
25. Como visitante, quiero reconocer de un vistazo el tipo de cada evento por el color y la etiqueta de su talón, para encontrar rápido lo que me interesa.
26. Como event owner, quiero elegir el tipo de mi evento al crearlo o editarlo, para que se muestre con su color en la portada.

## Implementation Decisions

- **Referencia de diseño:** de la home de Passline se toma solo la estructura (header con buscador, hero, filas por tiempo, tarjetas póster, botón de ver más). La identidad visual es la de tiketeAR: logo, tema oscuro y estilos de `assets/`. Las capturas y la página guardada de la referencia quedan fuera del repo (su carpeta se agrega al `.gitignore`).
- **Rutas:** `/events` es la landing pública y la entrada a toda la aplicación; la raíz `/` de catalog redirige a `/events` (lo implementa `etapa1-platform-navegacion`, ver `.scratch/navegacion/spec.md`).
- **Header:** logo con link a `/events`, buscador (texto y rango de fechas), "Mis reservas" cuando corresponda y, al final, el menú de usuario compartido de `ticketera-ui`, que resuelve la sesión. Sin accesos propios de ingreso, registro ni cuenta, y sin "Inicio", "Configuración" ni "Mis entradas".
- **Búsqueda simple:** `GET /api/v1/events` suma filtros opcionales de texto (coincidencia sin distinguir mayúsculas en el nombre del evento o en el lugar) y de rango de fechas (desde y hasta, inclusivos), combinables entre sí y con la paginación existente. Valores inválidos (fechas mal formadas, desde posterior a hasta, texto demasiado largo) responden 422. La búsqueda avanzada (tipo, organizador, participante y orden por relevancia) queda para la Etapa III.
- **Dos imágenes por evento:** campos opcionales para la imagen de hero (horizontal) y la de tile (póster vertical 4:5). Guardan una ruta relativa dentro de los assets de catalog; el dominio rechaza URLs, rutas absolutas y rutas que salen de esa carpeta. Mientras no exista la creación de eventos, solo los cargan la semilla de demo y las migraciones; la subida de imágenes por el owner llega con la creación de eventos. La API devuelve las dos rutas, o nulo si no están.
- **Imágenes de respaldo:** una imagen de marca para el hero y un póster genérico para las tarjetas, en los assets compartidos, usadas cuando un evento no tiene la imagen correspondiente.
- **Origen de las imágenes:** las de demo y las de respaldo se descargan de bancos con licencia libre (Unsplash o Pexels) y se guardan en el repo, con su origen, autor y licencia anotados en un README de los assets. No se enlazan imágenes externas.
- **Hero:** un carrusel con los próximos eventos publicados que tienen imagen de hero (hasta una cantidad acotada, por ejemplo cinco), cada uno con su nombre, su fecha y un acceso al evento. Si ninguno tiene imagen de hero, el hero muestra la imagen de marca.
- **Secciones:** "Este fin de semana" (sábado y domingo de la semana en curso, o el próximo si ya pasó) y "Esta semana" (desde hoy hasta el domingo), calculadas a partir de la fecha de cada evento y omitidas si no tienen eventos; después, la grilla de próximos eventos ordenados por fecha con el botón "Ver más eventos", que pide la página siguiente de la API. Con una búsqueda activa, la landing muestra solo los resultados en la grilla.
- **Tarjeta:** un boleto. Arriba, el póster 4:5 (o el de respaldo); una línea perforada con muescas lo separa del talón, donde la foto no entra. El talón muestra solo los datos: lugar en tamaño chico, nombre, bloque grande con el día y el mes y año, la hora, el precio desde y una etiqueta con el tipo de evento, sobre el color de ese tipo. Sin indicador de agotado mientras sales no informe disponibilidad. Ver `docs/mockups/catalog/landing.svg`.
- **Tipo de evento:** campo nuevo del evento, de una lista fija: concierto, jazz, teatro, electrónica, folk y danza. Cada tipo tiene un color de talón, tomado de los tonos de las fotos de ese tipo, con el texto principal en 10:1 o más y el secundario en 7:1 o más. Es obligatorio para publicar: el formulario de gestión de eventos del owner suma el selector y la publicación rechaza un evento sin tipo. Los eventos que ya existen quedan sin tipo y su talón usa el color de la marca, sin etiqueta, hasta que el owner lo elija. La semilla de demo define el tipo de cada evento. Adelanta parte de las categorías: las secciones por categoría y la búsqueda por tipo siguen en la Etapa III.
- **Fondo:** la landing no lleva la ilustración de boletos de la marca que tienen de fondo las demás páginas, porque compite con las fotos.
- **Contrato de catalog:** la consulta de eventos suma los filtros, los campos de imagen y el tipo; se actualiza la spec de la API y, si corresponde, el contrato `catalog/event-contract`.
- **Mockup:** antes de implementar se crea el mockup de la landing en `docs/mockups/catalog/` (con eventos, sin resultados de búsqueda y sin eventos), con el hero, las secciones y las tarjetas.
- **Responsive:** la grilla y las filas se adaptan al ancho (filas desplazables en pantallas chicas).

## Testing Decisions

- **Qué es un buen test:** se prueba lo observable (la respuesta de la API y lo que la página muestra según los datos), no detalles internos de los componentes.
- **Seam 1, API `GET /api/v1/events` con la base real (testcontainers):** filtros de texto y de fechas, solos y combinados con la paginación; coincidencia sin distinguir mayúsculas en nombre y lugar; rangos inclusivos; validaciones (fechas mal formadas, desde posterior a hasta, texto demasiado largo e intentos de inyección SQL dan 422); campos de imagen presentes o nulos; tipo presente, o nulo en un evento anterior al campo; semilla de demo con sus imágenes y tipos y sin duplicados al reiniciar.
- **Seam 2, State de la página `/events`** (unitarios con un reloj fijo y un caso de uso falso, como los tests actuales de la página): el hero con los próximos eventos que tienen imagen y el respaldo de marca cuando no hay ninguno; las filas "Este fin de semana" y "Esta semana" según la fecha; la búsqueda desde el header; el botón "Ver más eventos"; las imágenes de respaldo en las tarjetas; el color y la etiqueta del talón según el tipo, y el color de la marca sin etiqueta cuando falta; los estados vacío, sin resultados y de error; el header con el menú compartido; el texto con `<script>` se muestra escapado.
- **Seam 3, validación en el dominio** (unitarios): la ruta de imagen acepta rutas relativas dentro de los assets de catalog y rechaza URLs, rutas absolutas y rutas con `..`; el tipo acepta solo los valores de la lista, y publicar un evento sin tipo falla.
- **Prior art:** los tests de la página y de la API de eventos del change `etapa1-catalog-listar-eventos` y los tests de la semilla de demo.

## Out of Scope

- Búsqueda avanzada (por tipo, organizador, participante, relevancia) y secciones por categoría: Etapa III. El campo tipo sí entra ahora, para el color del talón.
- Eventos destacados elegidos a mano o banners promocionales.
- La página de detalle del evento y la compra.
- Subida de imágenes por el owner y su procesamiento (recorte, tamaños): llega con la creación de eventos.
- Indicador de agotado o de últimas entradas: depende de sales.
- Selector de país, idioma o ciudad.
- Fila de logos de venues.

## Further Notes

- Se implementa en un change nuevo de catalog (por ejemplo `etapa1-catalog-landing`) después de archivar `etapa1-catalog-listar-eventos`, coordinado con quien lleva ese change.
- Las capturas de referencia están en `docs/mockups/catalog/referencias/` solo en la máquina local; no forman parte del repo.

## Comments

- 2026-12-03: implementada en el change de OpenSpec `etapa1-catalog-landing` (rama
  `feature/catalog/etapa1-catalog-landing`), pendiente de archivar. Alcance: `tipo` obligatorio para
  publicar, `imagen_hero` e `imagen_tile` cargadas solo por la semilla, búsqueda por texto y fechas
  en la API y en el header, hero, filas por fecha y grilla de boletos. Quedan para más adelante la
  subida de imágenes por el owner, `imagen_credito` e `imagen_descripcion`.
- 2026-12-03: estado `done`; el change se archivó y llegó a `dev` (#118, #119).
- 2026-12-14: en la Etapa II se añadió la UI de Recommendations en la landing (#263, #267);
  ver [tracker de Recommendations](../recommendations/spec.md). El cierre previo de la landing
  no cambia.
