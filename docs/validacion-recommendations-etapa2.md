# Validación final de Recommendations — Etapa II

- **Fecha:** 2026-12-14.
- **Base validada:** `dev` en `91e3ced0dbd951380bb48bd4c10584d40aa454f7`, con la UI de #267
  y el correctivo de despliegue de #269.
- **Regresión:** 5.018 pruebas aprobadas, 0 fallidas, 0 errores y 0 omitidas, en 15 suites;
  11 min 51 s de ejecución en paralelo. Catalog: 923; Sales: 1.270; Recommendations: 62;
  dataset: 214. También pasaron `uv lock --check`, Ruff global (lint y formato, 859
  archivos), OpenSpec estricto (58 ítems en ese SHA) y `docker compose --env-file .env.example config -q`.

## Validación funcional

Se construyeron y levantaron las imágenes del SHA en un proyecto Compose aislado. `db-init`
terminó con código 0 y los servicios con healthcheck quedaron sanos. La interfaz del Simulador
respondió sin iniciar carga.

- En Catalog se comprobó la landing en navegador, anónima y autenticada, y la selección
  dependiente de provincia y ciudad. Por API se comprobó guardar, recuperar, modificar y
  limpiar preferencias.
- Una compra simulada apareció en ambos agregados internos de Sales, alimentó la popularidad
  y la personalización, y el evento comprado dejó de recomendarse a ese usuario. Una vista
  registrada alimentó «Porque viste». Se observaron aciertos e invalidación al cambiar
  preferencias o registrar una vista.
- Sin Sales hubo HTTP 200 con aviso; sin Catalog hubo HTTP 200 con últimos candidatos si había
  copia reciente, o 503 sin ella. Se verificó recuperación antes de detener únicamente QA,
  sin tocar datos ni volúmenes principales.

## Límites y seguimiento

- **Redis detenido:** HTTP 200 con resultados en **27,56 s**; un intento previo agotó el
  timeout del cliente de 22 s. Tras restablecer Redis, una consulta respondió en 0,06 s y
  volvió a poblar la caché. Son observaciones de QA, no un SLA ni un resultado de carga.
- **Calidad del motor:** la evaluación offline histórica usó 1.500 eventos y 300 personas
  sintéticas. Las compras simuladas derivan de los gustos que definen relevancia; las métricas
  del [ADR-0005](adr/0005-estrategia-de-recomendacion-hibrida-de-eventos.md) comparan
  configuraciones, no prueban precisión con usuarios reales. No se repitió en este cierre.
- **Contrato de eventos de Catalog:** Redis Streams, entrega versionada y outbox transaccional
  siguen pendientes de alineación con el equipo. La consulta directa por ID y su aviso HTTP
  no reemplazan ni dan por cumplidos esos requisitos.
