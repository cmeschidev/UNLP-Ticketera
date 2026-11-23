# Tasks

Microservicio: `catalog`, **Etapa 1 (Core)**. Branch:
`feature/catalog/etapa1-catalog-listar-eventos`, creada desde `service/catalog`. Los archivos de
este change van en los cuatro artefactos de OpenSpec (`proposal.md`,
`specs/catalog/event-catalog/spec.md`, `design.md` y este `tasks.md`).

Nota sobre `N`: en `docs/bitacora.md`, `catalog` aparece como "N = 2" porque es el índice del
microservicio en la convención de puertos (`3002`/`8002`); en `etapa<N>-...`, N es el número de
etapa. Este change es `etapa1-...`, por lo que la etapa es 1, no 2.

Convención de nomenclatura cerrada:

- API: `GET /api/v1/events`, tag OpenAPI `events`, parámetros `page`/`size`.
- Ruta técnica de Reflex: `/events`; título y textos visibles en español ("Eventos", "Fecha",
  "Hora", "Lugar", "Precio").
- Dominio, casos de uso y repositorios en español: `Evento`, `Sector`, `ListarEventos`,
  `RepositorioEventos`.
- DTOs en español, patrón `UsuarioOut`/`PaginaUsuarios`: `EventoOut`, `SectorOut`,
  `PaginaEventos`.
- Campos JSON coherentes con los contratos existentes, no traducidos por cambiar la URL:
  `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`,
  `precio_desde`, `sectores`, y `items`/`page`/`size`/`total` en la envoltura.
- Estado de Reflex `EventosState`, como `InicioState`.

## 1. Dominio y aplicación (`catalog`)

- [x] 1.1 Definir las entidades `Evento` y `Sector` en `domain/` (validaciones de fecha solo de tipo: `date`/`time`/`datetime`, sin comparación `inicio_venta <= fecha_inicio` ni prohibición de fechas pasadas; capacidad y precio; nombres de sectores no únicos), el filtro de publicados, el cálculo de `precio_desde` (`None` si no hay sectores) y el puerto `RepositorioEventos`; no crear vistas intermedias; escribir tests unitarios de invariantes y del filtro, y verificarlos con `uv run pytest tests/unit`
- [x] 1.2 Implementar el caso de uso `ListarEventos` con normalización de `page`/`size`, orden por `fecha_inicio` e `id`, `total` de publicados y página vacía; agregar el error `CatalogoNoDisponible`; escribir tests unitarios con repositorio en memoria (paginación, orden, total y página vacía) y verificarlos con `uv run pytest tests/unit`

## 2. Infraestructura y migración (`catalog`)

- [x] 2.1 Agregar los modelos SQLModel `EventoRow` y `SectorRow` en el schema `catalog` con índice en `(publicado, fecha_inicio, id)` y FK; sin restricción única sobre el nombre del sector; generar la migración con `reflex db makemigrations` y verificar el diff contra el diseño
- [x] 2.2 Agregar la semilla demo idempotente (tres eventos con ids fijos, sectores "Platea numerada"/"Campo no numerado", `ON CONFLICT (id) DO NOTHING`) y el `down_revision` correcto; escribir tests de integración con testcontainers de tablas, semilla, reinicio sin duplicados y downgrade, y ejecutarlos con `uv run pytest -m integration`
- [x] 2.3 Implementar `RepositorioEventosSQL` con parámetros enlazados (`COUNT` + `SELECT ... WHERE publicado = true ORDER BY fecha_inicio, id LIMIT/OFFSET`) y traducir fallos de conexión a `CatalogoNoDisponible`; conectarlo en el `Container`; escribir tests de integración de paginación, total, orden, página vacía, intento de inyección en parámetros y evento no publicado, y verificarlos con `uv run pytest -m integration`

## 3. API (`catalog`)

- [x] 3.1 Agregar los DTOs `EventoOut`, `SectorOut` y `PaginaEventos` en `presentation/api/schemas.py` (`id`, `nombre`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `precio_desde` como cadena o `null` si no hay sectores, `sectores`; envoltura `items`/`page`/`size`/`total`, importes como cadena) y el router `GET /api/v1/events` con tag `events`, summary en español, `response_model` y respuestas 422/503/500 en OpenAPI; escribir tests unitarios del contrato, del ejemplo de respuesta y de `/docs`, y verificarlos con `uv run pytest tests/unit`
- [x] 3.2 Registrar en `create_app()` los handlers de `CatalogoNoDisponible` → 503 y de excepción no controlada → 500 con mensajes genéricos, `ErrorOut`, `X-Request-ID` y log sin secretos; escribir tests unitarios que comprueben que un mensaje con DSN/SQL/credencial no aparece en el body, y verificarlos con `uv run pytest tests/unit`
- [x] 3.3 Cablear el router y escribir tests de integración del endpoint anónimo y con token, parámetros inválidos (incluido SQL en la query), base caída (503), fallo inesperado (500), consultas simultáneas, reintento idéntico, identity caído anónimo (200) vs con token (503), token vencido (401) y claves en caché (200); verificar con `uv run pytest -m integration` que OpenAPI documenta la ruta y el tag `events`

## 4. Interfaz y documentación (`catalog`)

- [ ] 4.1 Implementar la página `/events` y `EventosState` con título "Eventos" y etiquetas "Fecha", "Hora", "Lugar" y "Precio", carga, tarjetas, estado vacío y aviso de error, sin llamar a `resolve_page_session`; el encabezado muestra "Ingresar"/"Registrarse" para anónimos y "Mi cuenta"/"Cerrar sesión" con sesión válida, validando la cookie con el `TokenValidator` del contenedor; usar `rx.text`/`rx.heading` para escapar datos y reutilizar logo/favicon/clases `tk-*` sin alterar rutas ni campos JSON; registrar la ruta en `catalog.py` sin tocar `/`; escribir tests unitarios de los cuatro estados, de las etiquetas, del encabezado por sesión y de XSS con `<script>alert(1)</script>`, y verificarlos con `uv run pytest tests/unit`
- [ ] 4.2 Crear el mockup `docs/mockups/catalog/events.svg` con el estado con eventos y el vacío, y actualizar `services/catalog/README.md` y la sección "Cómo levantar y verificar" del `README.md` raíz con `/events`, `GET /api/v1/events`, el paso de verificación y la nota del cookie vencido; verificar que los enlaces y la ruta documentada existen

## 5. Verificación final

- [ ] 5.1 Desde un clon limpio y solo con Docker, ejecutar `docker compose up --build --wait` y verificar: `catalog` `healthy`, `GET /api/v1/events` en `:8002` devuelve los eventos demo paginados y ordenados con los campos `nombre`/`fecha_inicio`/`precio_desde`/`sectores`, `/docs` los documenta bajo el tag `events`, `http://localhost:3002/events` los muestra sin sesión con encabezado de visitante y etiquetas en español, el reinicio no duplica la semilla, un parámetro con SQL da 422 y un nombre con `<script>` se ve como texto
- [ ] 5.2 Ejecutar `uv run pytest` completo en `services/catalog` y `openspec validate etapa1-catalog-listar-eventos --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` y archivar con `/opsx:archive etapa1-catalog-listar-eventos`.
- Abrir el PR de `feature/catalog/etapa1-catalog-listar-eventos` contra `service/catalog`.
