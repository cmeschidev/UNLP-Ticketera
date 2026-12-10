## Why

Sales genera filas de 10 asientos a partir del listado de Catalog. Debe poder interpretar la
distribución publicada antes de que Catalog permita vender sectores con filas de otro tamaño.

## What Changes

- Usar `asientos_por_fila` en sectores numerados y conservar el valor 10 cuando el campo falta o
  es `null`. Los sectores generales siguen sin asientos.
- Rechazar valores no nulos que no sean enteros de 1 a 100 y conservar la fórmula de UUID5.

## Capabilities

### Modified Capabilities

- `sales/inventory-sync`: generación de asientos desde la distribución publicada.

## Impact

El cambio sirve tanto para el ciclo periódico como para la sincronización por evento. Sales puede
desplegarse con el Catalog anterior. Los cambios de API, UI y notificación de Catalog quedan para
su propia entrega.
