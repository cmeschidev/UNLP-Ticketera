# 01 — Limpieza del header de sales

Status: done
Spec: [`sales-menu-usuario`](../spec.md)
Change OpenSpec sugerido: `etapa1-sales-header-limpieza` (separado del issue 02 para no esperar a platform)
Depende de: nada (usa solo lo que ya está en `dev`)

## Contexto

`encabezado()` en `services/sales/sales/presentation/pages/evento.py` tiene un link "Inicio" que
repite al logo y recibe `siguiente`, que ya no usa (`del siguiente`). Las seis páginas que lo usan
calculan `siguiente` igual.

## Pendiente

- Quitar el link "Inicio" del header.
- Quitar el parámetro `siguiente` de `encabezado()` y el campo `siguiente` de los States de evento,
  reserva, compra, entrada, mis_entradas y mis_reservas (con el código que lo calcula en `on_load`).
- Actualizar `tests/unit/test_encabezados.py`: el visitante ve logo y menú, sin "Inicio".

## Criterios de aceptación

- Ningún header de sales muestra "Inicio"; el logo sigue llevando a `/events` de catalog.
- `encabezado()` no tiene el parámetro `siguiente` y ningún State de sales tiene ese campo.
- `uv run pytest services/sales/tests/unit`, `uv run ruff check` y `uv run ruff format --check` pasan.

## Comments

- 2026-11-29: hecho en `etapa1-sales-header-limpieza` (archivado en `openspec/changes/archive/2026-11-29-etapa1-sales-header-limpieza/`).
