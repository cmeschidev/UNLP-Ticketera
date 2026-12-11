## Diseño

Compose configura `SALES_API_URL`, `SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET` y `AUTH_TOKEN_URL`
para Catalog. Se reutiliza `SERVICE_CLIENT_CATALOG_SECRET` y el rol de servicio `sales:inventario`.
La configuración puede integrarse después de Sales y antes del código de Catalog que la consume.
No hay cambios de servicio, credenciales de Identity, migraciones ni datos de semilla.
