# catalog — Catálogo de eventos

Microservicio N = 2 de tiketeAR: interfaz Reflex en `http://localhost:3002` y API en
`http://localhost:8002` (Swagger en `/docs`).

Responsabilidad: los eventos (fecha, horario, lugar e inicio de la venta), los lugares con sus
sectores, capacidades y precios, y la publicación de eventos por sus organizadores
(`event_owner`).

El catálogo es público:

- `GET /api/v1/events`: lista paginada de eventos publicados, ordenada por `fecha_inicio` e `id`.
  Acepta `page` (default 1) y `size` (default 20, máximo 100) y responde
  `{"items": [...], "page": 1, "size": 20, "total": 3}`. Cada evento incluye `nombre`,
  `fecha_inicio`, `hora_inicio`, `lugar`, `precio_desde` y `sectores`. No exige sesión. Los fallos
  dan mensajes genéricos (503 si la base no está disponible, 500 ante fallos inesperados) y no
  exponen DSN, SQL ni credenciales.
- Página `/events`: catálogo público que no llama a `resolve_page_session`. Muestra el título
  "Eventos", las etiquetas "Fecha", "Hora", "Lugar" y "Precio", una tarjeta por evento y los
  estados de carga, sin eventos y de error. Es la entrada a toda la aplicación. El encabezado tiene el
  logo, "Mis reservas" para un cliente con reservas pendientes y, al final, el menú de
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
- `/owner/events` lista borradores y publicados con su estado, pagina de 20 en 20 y ofrece
  "Nuevo evento" y el enlace al detalle. `/owner/events/nuevo` valida nombre, descripción, lugar,
  dirección, fecha y hora de inicio e inicio de la venta (con zona horaria) y navega al detalle tras
  guardar. En el detalle se puede editar el borrador y publicarlo tras confirmar; una vez
  publicado queda en solo lectura. Un evento ajeno o inexistente muestra "Evento no encontrado" y
  una sesión sin el rol muestra "Sin permiso".

Base común del servicio:

- `GET /health` y `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity.
- Página `/`: lleva a `/events`, la entrada de tiketeAR, sin pedir sesión.
- Schema `catalog` en PostgreSQL, con la tabla `log_entry` de la bitácora; las migraciones se
  aplican al arrancar el contenedor.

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
el detalle por id permite consultar, editar y publicar ajenos sin cambiar el `owner_id`. Las semillas
demo pertenecen a otros owners, por eso el listado propio arranca vacío. Los eventos publicados desde
esta interfaz no tienen sectores (`precio_desde` es `null`): son visibles en `/events` pero no
vendibles hasta que exista el contrato de inventario.

**Riesgo conocido (decisión 8 del [design](../../openspec/changes/archive/2026-11-23-etapa1-catalog-listar-eventos/design.md)):**
con una cookie vencida, el middleware global rechaza las peticiones de estado de Reflex con
401/503 antes de cargar la página, que puede no hidratarse. Usar una sesión limpia para verificar;
el middleware no se modifica en este change.
