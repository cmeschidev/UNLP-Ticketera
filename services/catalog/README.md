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

**Riesgo conocido (decisión 8 del [design](../../openspec/changes/etapa1-catalog-listar-eventos/design.md)):**
con una cookie vencida, el middleware global rechaza las peticiones de estado de Reflex con
401/503 antes de cargar la página, que puede no hidratarse. Usar una sesión limpia para verificar;
el middleware no se modifica en este change.
