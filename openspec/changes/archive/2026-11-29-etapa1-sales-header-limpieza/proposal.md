# Proposal

## Why

El header de las páginas de sales tiene un link "Inicio" que hace lo mismo que el logo (los dos llevan
a `/events` de catalog), y `encabezado()` recibe un parámetro `siguiente` que descarta apenas entra
(`del siguiente`). Pese a eso, las seis páginas que lo usan lo siguen calculando en su `on_load`. Es la
primera parte de la spec `.scratch/sales-menu-usuario/` (issue 01), que alinea el header de sales con
el formato acordado para todos los servicios. Esta parte no depende de `ticketera-ui` ni de platform,
así que se puede hacer ya.

Etapa I de `docs/requerimientos.pdf`: mejora de las interfaces del flujo de compra de entradas (los
mockups de sales y su navegación). No suma requisitos funcionales nuevos.

## What Changes

- El header de sales deja de mostrar el link "Inicio". El logo sigue llevando a `/events` de catalog.
- "Mis reservas" y "Mis entradas" se muestran con las mismas condiciones que hoy, y el menú de usuario
  compartido sigue siendo el último elemento.
- `encabezado()` pierde el parámetro `siguiente`. Los States de evento, reserva, compra, entrada,
  mis_entradas y mis_reservas pierden el campo `siguiente` y el código de `on_load` que lo calcula.
- Se actualizan `tests/unit/test_encabezados.py` y el paso del README que verifica el header de sales.

Fuera de este change, y en `etapa1-sales-menu-usuario` (issue 02, espera a platform): el logo
compartido `logo_inicio()`, la raíz `/` con `pagina_raiz()`, pasar "Mis entradas" al menú de usuario
y dejar de consultar los tickets para el header.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/service-base`: se agrega el requisito "Encabezado de las páginas de sales", que hoy no está
  especificado: logo hacia el catálogo, sin "Inicio", "Mis reservas" y "Mis entradas" condicionados
  al rol `customer` y el menú de usuario al final.

## Impact

- Código: `services/sales/sales/presentation/pages/` (`evento.py`, `reserva.py`, `compra.py`,
  `entrada.py`, `mis_entradas.py`, `mis_reservas.py`). `inicio.py` no se toca: su header propio
  queda para el issue 02.
- Tests: `services/sales/tests/unit/test_encabezados.py`.
- Documentación: README, en el paso de la página del evento de sales. Los mockups de
  `docs/mockups/sales/` no muestran "Inicio", así que no cambian.
- Sin cambios en el dominio, los casos de uso, la API, la base, las migraciones, los eventos, las
  llamadas a otros servicios ni `docker-compose.yml`.

## Rollback

Revertir el commit del change en `feature/sales/etapa1-sales-header-limpieza` (o el merge en
`service/sales`). No hay datos ni migraciones que deshacer. Basta con reconstruir la imagen de sales
con `docker compose up --build sales`.
