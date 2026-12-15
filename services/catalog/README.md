# catalog — Catálogo de eventos

Microservicio N = 2 de tiketeAR: interfaz Reflex en `http://localhost:3002` y API en
`http://localhost:8002` (Swagger en `/docs`).

Responsabilidad: los eventos (fecha, horario, lugar e inicio de la venta), los lugares con sus
sectores, capacidades y precios, y la publicación de eventos por sus organizadores
(`event_owner`).

El catálogo es público:

- `GET /api/v1/events`: lista paginada de eventos publicados, ordenada por `fecha_inicio` e `id`.
  Acepta `page` (default 1) y `size` (default 20, máximo 100) y responde
  `{"items": [...], "page": 1, "size": 20, "total": 9}`. Filtros opcionales: `q` (1 a 100
  caracteres, busca en el nombre o el lugar sin distinguir mayúsculas; `%` y `_` son literales),
  `desde` y `hasta` (fechas ISO, rango inclusivo sobre `fecha_inicio`), `provincia` y `ciudad`
  (localidad estructurada, sin distinguir mayúsculas) y `tipo` (uno de los seis vigentes); `desde`
  posterior a `hasta` da 422 con `campo`. El total cuenta con el mismo filtro. Cada evento incluye `nombre`,
  `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `ciudad`, `provincia` (nulas si no se cargaron),
  `precio_desde`, `sectores`, `tipo`, `owner_id` (el `sub`
  del organizador en identity), `moneda` (siempre `ARS`, la de todos los precios) y las rutas
  relativas `imagen_hero` e `imagen_tile` (o `null`). No exige sesión. Los fallos
  dan mensajes genéricos (503 si la base no está disponible, 500 ante fallos inesperados) y no
  exponen DSN, SQL ni credenciales.
- `GET /api/v1/events/{evento_id}`: consulta entre servicios de un evento publicado (contrato
  `catalog/event-contract`), separada de la gestión del organizador. Exige un token de servicio
  con el rol `catalog:reader` o un usuario `admin` (sin token 401; sin esos roles 403) y devuelve
  `evento_id`, `owner_id`, `nombre`, `estado` (`publicado`), `inicio` y `fin` en UTC
  (`fin` es `null` si el evento no tiene fecha de fin), `ciudad` y `provincia` (o `null`),
  `version_evento`, `inicio_venta`,
  `moneda` (`ARS`) y `sectores` (con `asientos_por_fila`): la configuración mínima para que
  sales sincronice el inventario por ID sin recorrer el listado. Suma, como datos descriptivos,
  `lugar` y las rutas `imagen_hero` e `imagen_tile` (o `null`), que sales guarda para mostrar las
  entradas del cliente. Hoy `version_evento`
  vale siempre `1` y no se persiste: un evento publicado no cambia, así que no hay contador que
  incrementar hasta que existan cambios posteriores a la publicación (stream/outbox). Un evento
  inexistente o en borrador responde el mismo 404. La gestión del organizador sigue en
  `/api/v1/owner/*`; sales usa este endpoint solo para la sincronización individual y mantiene
  la reconciliación periódica desde el listado público.
- Página `/events`: la landing pública, que no llama a `resolve_page_session`. Es la entrada a toda
  la aplicación. Tiene un buscador en el encabezado (formulario GET con `q`, `desde` y `hasta` en la
  URL), un hero con los próximos eventos que tienen imagen (o el respaldo de marca), las filas
  "Este fin de semana" y "Esta semana" según la fecha de Buenos Aires, y la grilla "Próximos
  eventos" con "Ver más eventos". Cada evento es un boleto con la foto del tipo y el talón del color
  del tipo (`colores_tipo.py` y las clases `tk-boleto--<tipo>`); sin tipo usa el color de la marca.
  Muestra los estados de carga, sin eventos, sin resultados, búsqueda inválida y no disponible.
  Debajo del carrusel, a la izquierda, la columna «Recomendaciones» del servicio
  `recommendations` (consumido server-side vía `RECOMMENDATIONS_API_URL`, reenviando la cookie
  de sesión): tres bloques («Eventos populares» o «Populares en tu zona» según haya zona
  elegida/guardada, «Recomendados para vos» y «Porque viste…») con tarjetas compactas
  (miniatura, nombre, localidad, fecha localizada y motivo, sin puntajes). La provincia y la
  ciudad se eligen sin sesión (base de provincias argentinas y sus ciudades principales,
  más las localidades de todos los publicados vía `localidades()` del repositorio; la ciudad
  depende de la provincia elegida) y con sesión la columna muestra el resumen persistente
  «Tus intereses» (localidad y tipos guardados, desde el servidor) con editar (✎, abre el
  modal «Mis preferencias»: selects de provincia/ciudad — cualquier localidad argentina,
  haya o no eventos, con texto libre para ciudades fuera de la lista — y tipos) y limpiar
  (icono de papelera, con confirmación; usa el PUT con nulos y tipos
  vacíos, sin tocar historial de compras ni visualizaciones). Guardar o limpiar invalida la
  caché de resultados en recommendations (60 s de TTL como respaldo) y recarga la columna,
  mostrando confirmación visible. La zona de exploración es temporal e independiente de lo
  guardado: «Volver a mi zona» la restaura o «Ver todas las localidades» la quita, conservando
  las demás señales (historial, vistas, tipos). Al hacer clic en un evento con sesión se
  registra la visualización antes de navegar a sales. Sin resultados un bloque no se muestra;
  si recommendations no responde, la columna avisa sin bloquear el catálogo. El carrusel rota
  cada 2,5 s (transición horizontal de 600 ms, circular animado sin saltos vía clones, con
  puntos; se pausa ante hover/foco/contacto táctil/arrastre conservando la posición y no
  rota con `prefers-reduced-motion`). En pantallas ≤ 900 px hay pestañas «Próximos
  eventos»/«Para vos» bajo el carrusel (catálogo por defecto) que, al desplazarse, se pegan
  bajo el encabezado sticky —sin fila nueva— y vuelven a su lugar al subir. Con búsqueda
  activa (`q`/`desde`/`hasta`) la
  columna no aparece, «Volver a todos los eventos» restaura la landing y el buscador no
  cambia. El encabezado es sticky también en móvil, compacto y con las fechas dentro del
  desplegable «Filtros». En escritorio la landing ocupa el 96 % (máx. 1800 px), la columna es
  de 320 px con scroll vertical propio bajo el encabezado y la grilla muestra 3 columnas
  (4 en pantallas grandes).
  El encabezado tiene el logo, "Mis reservas" para un cliente con reservas pendientes y, al final, el menú de
  usuario compartido ([`ticketera-ui`](../../packages/ticketera-ui/README.md)); si la página llega a
  ejecutar `on_load`, una cookie vencida, inválida o un fallo de identity deja el encabezado de
  visitante, sin redirigir. El middleware global puede responder 401/503 antes de que Reflex
  hidrate (ver más abajo). Los datos se
  renderizan con `rx.text`/`rx.heading` y se reutilizan el logo, el favicon y las clases `tk-*`
  de [`assets/`](../../assets/README.md).

Gestión del organizador disponible:

- API en `/api/v1/owner`: `POST /events` (alta como borrador), `GET /events` (listado propio
  paginado), `GET /events/{evento_id}` (detalle), `PUT /events/{evento_id}` (edición de borradores) y
  `POST /events/{evento_id}/publish` (publicación atómica). La colección y el alta exigen
  `event_owner`; el detalle, la edición y la publicación admiten `event_owner` sobre sus eventos o
  `admin` por id. El `owner_id` siempre se deriva del token; los tokens de servicio se rechazan.
- Páginas Reflex `/owner/events`, `/owner/events/nuevo` y `/owner/events/{evento_id}`: las dos
  primeras exigen `event_owner` y el detalle admite también `admin`. No hay ruta ni enlace
  `/admin/...`. Las tres páginas resuelven la sesión con `resolve_page_session` y llaman directamente
  a los casos de uso del contenedor con `asyncio.to_thread`: no hacen HTTP interno a la API de
  `catalog` y no llaman a Sales ni a Payments. Los datos se renderizan como texto (`rx.text` y
  `rx.heading`); se muestran estados de carga, errores y confirmación, sin acciones duplicadas.
  El encabezado es el común (`platform/navigation`): el logo con link a la entrada y el menú de
  usuario, que ofrece "Mis eventos" con `TICKETERA_MENU_MIS_EVENTOS`.
- El evento tiene un `tipo` (`concierto`, `jazz`, `teatro`, `electronica`, `folk` o `danza`). El
  formulario lo pide con el selector "Tipo de evento"; un borrador puede no tenerlo, pero publicar
  sin tipo da 409 con `campo` `tipo`. Las imágenes (`imagen_hero` 960×540 e `imagen_tile` 600×750)
  las define por ahora solo la semilla: la API de gestión rechaza esos campos con 422. Las fotos
  demo están en [`assets/eventos/`](assets/eventos/README.md), con su autor y licencia.
- `/owner/events` lista borradores y publicados con su estado, pagina de 20 en 20 y ofrece
  "Nuevo evento" y el enlace al detalle. `/owner/events/nuevo` valida nombre, descripción, lugar,
  dirección, fecha y hora de inicio e inicio de la venta (con zona horaria) y navega al detalle tras
  guardar. En el detalle se puede editar el borrador y publicarlo tras confirmar; una vez
  publicado queda en solo lectura. Un evento ajeno o inexistente muestra "Evento no encontrado" y
  una sesión sin el rol muestra "Sin permiso".

Caché del listado público (ADR-0003, change `etapa2-catalog-cache-listado`):

- `ListarEventos` (la API `GET /api/v1/events`, la landing `/events` y el polling de sales) lee
  primero de Redis la clave `catalog:cache:eventos:v<N>:p<page>:s<size>:<filtro>` (`todos` o un hash
  de los filtros), con TTL de 60 s. Si no está, consulta la base y guarda la página sin hacer esperar
  la respuesta. `GET /api/v1/events/{evento_id}` no se cachea.
- La versión `N` está en `catalog:cache:eventos:version`. Publicar la sube después del commit y antes
  de avisar a sales, así que la lectura siguiente ya trae el evento. Si Redis falla, se publica igual.
- `GET /api/v1/events` responde `Cache-Control: public, max-age=10`.
- Cada operación con Redis tiene un plazo total de `CACHE_TIMEOUT_SEGUNDOS` (0,5 s), resolución del
  nombre incluida. Ante un fallo responde desde la base y loguea `cache_no_disponible`; con 5 fallos
  seguidos deja de usar Redis 10 s y después prueba con una sola operación.
- `CATALOG_CACHE_HABILITADA=false` apaga la caché (para el stress test); al arrancar avisa
  `cache_deshabilitada`.
- `GET /api/v1/cache/estadisticas` (`admin`, `catalog:admin` o token de servicio con
  `catalog:stats_reader`) devuelve `{servicio, habilitada, errores, datos: {listado: {aciertos,
  fallos, tasa_aciertos}}}`. Los contadores están en Redis (`catalog:cache:stats:listado:*`) y vienen en
  `null` si Redis no responde; `errores` es de este proceso.

Base común del servicio:

- `GET /health` y `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity.
- Página `/`: lleva a `/events`, la entrada de tiketeAR, sin pedir sesión.
- Schema `catalog` en PostgreSQL, con la tabla `log_entry` de la bitácora; las migraciones se
  aplican al arrancar el contenedor. La semilla deja nueve eventos demo publicados (`e-1` a `e-9`,
  uno o más de cada tipo, entre el 21 y el 30 de diciembre de 2026) con sus sectores.

Mockups en [`docs/mockups/catalog/`](../../docs/mockups/catalog/README.md).

## Estructura

```text
catalog/
├── domain/           # entidades, reglas y eventos (Python puro)
├── application/      # casos de uso
├── infrastructure/   # SQLModel, Redis y clientes de otros servicios
├── presentation/
│   ├── api/          # routers FastAPI y DTOs (/health, /api/v1/...)
│   └── pages/        # páginas y State de Reflex
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3002 y API :8002 (requiere PostgreSQL y Redis)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```

### Levantar y verificar

Desde la raíz del repositorio, `docker compose up --build --wait` levanta todos los servicios
(ver el [README raíz](../../README.md)). Para verificar este servicio:

```bash
curl -s "http://localhost:8002/api/v1/events?page=1&size=20"
```

Debe devolver `{"items":[...],"page":1,"size":20,"total":3}` sin necesidad de sesión. En el
navegador, abrir `http://localhost:3002/events` sin sesión: se listan los eventos demo con sus
etiquetas en español y el ícono de persona que lleva al login, sin redirect. Si la
semilla no está cargada, se ve "No hay eventos publicados por ahora.".

Para verificar la gestión, entrar con `owner@ticketera.local` / `demo1234` en
`http://localhost:3001`, abrir `http://localhost:3002/owner/events` y crear un borrador desde
"Nuevo evento": al guardar se navega al detalle, donde "Publicar" pide confirmación y el estado pasa
a "Publicado". Con `admin@ticketera.local` / `admin1234`, `/owner/events` muestra "Sin permiso" pero
el detalle por id permite consultar, editar y publicar ajenos sin cambiar el `owner_id`. Los eventos
demo pertenecen al organizador demo (`00000000-0000-4000-8000-000000000101` en identity), así que
su listado arranca con los nueve publicados. Los eventos publicados desde
esta interfaz no tienen sectores (`precio_desde` es `null`): son visibles en `/events` pero no
vendibles hasta que exista el contrato de inventario.

**Riesgo conocido (decisión 8 del [design](../../openspec/changes/archive/2026-11-23-etapa1-catalog-listar-eventos/design.md)):**
con una cookie vencida, el middleware global rechaza las peticiones de estado de Reflex con
401/503 antes de cargar la página, que puede no hidratarse. Usar una sesión limpia para verificar;
el middleware no se modifica en este change.
