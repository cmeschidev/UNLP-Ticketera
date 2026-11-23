# Proposal

## Why

`catalog` ya arranca con su schema, healthchecks, API documentada y validación de sesión
(`etapa1-catalog-base`), pero no tiene eventos ni ninguna forma de consultarlos, aunque los
clientes compran tickets para eventos listados. Hace falta publicar un catálogo legible con datos
demo desde el primer arranque, sin mezclar todavía las reglas de creación, publicación y venta de
tickets, y sin introducir superficies de inyección SQL, XSS ni errores que filtren información.

Pertenece a la **Etapa 1 (Core)** de `docs/requerimientos.pdf`: cubre las APIs funcionales, los
mockups y los datos de demostración del catálogo. La búsqueda avanzada por tipo, organizador,
participante y fecha con orden por relevancia queda para la Etapa 3, y la caché del catálogo para
la Etapa 2.

## What Changes

- Nueva capability `catalog/event-catalog`: modela el evento publicado con su fecha, horario,
  lugar, inicio de venta y sectores/precios, y define quién puede consultarlo y cómo se muestra.
- `GET /api/v1/events`: listado público de eventos publicados, paginado (`page`, `size`) y ordenado
  por fecha de inicio, con tag OpenAPI `events`. Un request anónimo obtiene el mismo resultado que
  uno autenticado; el middleware global sigue respondiendo 401 a tokens inválidos/vencidos y 503
  cuando hay un token pero no hay claves de identity verificables.
- Nueva página pública `/events` de Reflex con todos sus textos en español ("Eventos", "Fecha",
  "Hora", "Lugar", "Precio"), tarjetas con nombre, fecha, hora, lugar y precio mínimo, estados
  vacío y de error, y un encabezado apto para visitantes: logo y accesos "Ingresar"/"Registrarse"
  sin sesión, y "Mi cuenta"/"Cerrar sesión" solo con sesión válida. Consultar el catálogo nunca
  exige autenticación ni redirige a identity.
- Seguridad básica: consultas parametrizadas (sin interpolación de entrada del cliente),
  validación de `page`/`size`, filtro de publicados en la consulta, render escapado de los datos
  del evento (sin HTML inyectado) y respuestas de error genéricas sin SQL, DSN, credenciales,
  tokens ni stack traces.
- Indisponibilidad identificable de PostgreSQL responde 503; los fallos inesperados responden 500.
  Ambos casos quedan documentados y probados, con el `request_id` en la respuesta y en la bitácora.
- Tablas del dominio en el schema `catalog` y migración nueva, con eventos demo idempotentes
  cargados al arrancar para que `docker compose up --build` muestre el catálogo sin pasos extra.
- Sin caché nueva: no se agregan `ETag`, `Cache-Control` ni claves de Redis en esta etapa. No se
  modela venta, reserva ni publicación de eventos; no hay contratos nuevos con otros servicios.
- Convención de nomenclatura cerrada: las rutas técnicas son inglesas (`GET /api/v1/events`,
  `/events`) y el tag OpenAPI es `events`; las clases de dominio, los casos de uso y los
  repositorios son españoles (`Evento`, `Sector`, `ListarEventos`, `RepositorioEventos`); los DTOs
  siguen el patrón `UsuarioOut`/`PaginaUsuarios` (`EventoOut`, `SectorOut`, `PaginaEventos`); los
  campos JSON siguen los contratos existentes (`nombre`, `fecha_inicio`, `precio_desde`,
  `sectores`, y `items`/`page`/`size`/`total` en la envoltura) y no se traducen por cambiar la URL
  a inglés; el idioma visible (español) no determina los nombres técnicos.

## Capabilities

### New Capabilities
- `catalog/event-catalog`: evento publicado y su consulta pública paginada, con la información
  mínima que un cliente necesita para elegir un evento.

### Modified Capabilities
<!-- Ninguna: la base, la sesión y las páginas existentes mantienen su comportamiento. -->

## Impact

- `services/catalog/`: capas `domain/` (entidades `Evento` y `Sector`), `application/` (caso de uso
  `ListarEventos` y error `CatalogoNoDisponible`), `infrastructure/` (modelos `EventoRow` y
  `SectorRow`, repositorio `RepositorioEventosSQL`, migración y semilla demo), `presentation/api/`
  (router `/api/v1/events`, DTOs `EventoOut`/`SectorOut`/`PaginaEventos` y manejo de errores) y
  `presentation/pages/` (página `/events` con `EventosState`).
- Tests nuevos unitarios (dominio, caso de uso, DTOs/OpenAPI y State) e integración (base con
  testcontainers, paginación/orden, seed idempotente, inyección SQL, XSS, errores 503/500 y
  encabezado según sesión).
- Documentación: `docs/mockups/catalog/events.svg`, `services/catalog/README.md` y la sección
  "Cómo levantar y verificar" del `README.md` raíz. `docker-compose.yml` y `.env.example` no
  necesitan cambios: el servicio ya existe y la semilla corre con sus migraciones.
- **Rollback:** revertir el commit del change y aplicar el downgrade de la migración para borrar
  las tablas de dominio y los eventos demo; `log_entry`, la sesión y los healthchecks quedan
  intactos. No hay servicios que dependan de este catálogo todavía.
