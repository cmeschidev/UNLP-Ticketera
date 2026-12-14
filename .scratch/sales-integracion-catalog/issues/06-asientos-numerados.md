# Asientos de los sectores numerados

Status: done

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Modelar los asientos de cada sector numerado (fila y número, con un id estable por asiento) y exponerlos, paginados, en la API.

## Por qué lo necesita sales

Sales vende butacas concretas y garantiza que no se vendan dos veces por el id del asiento (`asiento_evento_id`). Con solo la capacidad no hay butacas reales.

## Qué hace sales mientras tanto

Genera los asientos desde la capacidad del sector, en filas de 10 (A1..A10, B1..B10, ...). Cuando catalog los publique, el cambio de ids de asiento necesita una migración en sales para los ya vendidos.

## Comments
- 2026-12-03: triage. Independiente del contrato, pero grande: modelo de asientos, API paginada y migración en sales de los asientos ya vendidos.
- 2026-12-10: estado `done`. Catalog modela los asientos numerados con ids deterministas (`etapa2-catalog-gestion-sectores-asientos`) y sales usa `asientos_por_fila` (`etapa2-sales-layout-catalog`, PRs #158 y #159).
