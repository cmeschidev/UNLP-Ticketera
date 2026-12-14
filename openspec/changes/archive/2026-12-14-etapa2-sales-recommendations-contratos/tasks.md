# Tasks

- [x] 1.1 `GET /api/v1/usuarios/{usuario_id}/historial` y `GET /api/v1/estadisticas/eventos`
  en sales, con agregados SQL sobre tickets `VALIDO`, solo rol `sales:recommendations_reader`.
- [x] 1.2 Contratos formalizados en `sales/recommendations-data` (historial con eventos
  pasados; vendidos por evento; exclusión de pendientes/no confirmadas).
- [x] 1.3 Tests unitarios de los casos de uso y de integración de ambos endpoints (autorización
  401/403, exclusión de cancelados y no pagos, usuario sin compras).
- [x] 1.4 Documentar ambos contratos en el README de sales.
