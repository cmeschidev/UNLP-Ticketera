## Context

El diseño aprobado de `recommendations` ubica los contratos internos en sales: este servicio es
dueño de reservas, órdenes y tickets, y el de recomendaciones no debe leer su base. Los dos
endpoints nuevos consumen el mismo patrón que el resto de la API (router FastAPI, caso de uso
en `application/`, repositorio SQL en `infrastructure/`, DTOs Pydantic) y la lectura corre
sobre `LecturaDeComprasSql` en transacción de solo lectura, ya existente.

## Decisión

- **Agregados en SQL sobre `ticket`.** `TicketRow` ya trae `evento_id`, `usuario_id`, `estado`
  y `creado_en`; el historial es `COUNT + MAX(creado_en) GROUP BY evento_id WHERE usuario …
  AND estado='VALIDO'` y las estadísticas el mismo agregado sin el filtro de usuario. Una
  consulta por endpoint, sin N+1 ni carga de entidades.
- **Solo fieles a la venta.** Cuentan únicamente tickets `VALIDO` (emitidos tras pago): las
  reservas pendientes no tienen ticket y las compras no confirmadas tampoco; los tickets
  `CANCELADO`/`DEVUELTO` quedan fuera. Nunca se aproxima la popularidad con reservas.
- **Autorización:** `require_service("sales:recommendations_reader")` en ambos. El
  `usuario_id` del historial viene del path (cliente de servicio confiable, mismo patrón que
  las estadísticas del dashboard); ningún usuario puede consultar historiales ajenos porque el
  endpoint no acepta tokens de usuario.
- **Errores:** sin compras ⇒ lista vacía con 200 (no es un error: es el cold start). Usuario
  con formato inválido ⇒ 422 de FastAPI. Fallo de base ⇒ handler global existente.

## Fuera de alcance

La caché de estos agregados (fila propia en ADR-0003, cuando exista el servicio), el puntaje y
las preferencias/visualizaciones (servicio `recommendations`, incrementos siguientes).
