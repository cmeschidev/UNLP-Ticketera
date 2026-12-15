# Tasks

- [x] 1.1 `GET /api/v1/recommendations` con las tres estrategias, anónimo (cold start) y con
  sesión; zona explícita por sobre la guardada y `evento_id` de contexto.
- [x] 1.2 Motor determinista en el dominio con `Pesos` centralizados, normalización por señal
  disponible, exclusiones (pasado, venta cerrada, comprado, contexto en «porque viste»),
  desempate determinista y motivos desde señales reales.
- [x] 1.3 Clientes HTTP autenticados de catalog (una pasada paginada por pedido) y de sales
  (historial + vendidos); degradación ante sales con `avisos` y 503 ante catalog caído.
- [x] 1.4 Abstracción `ProveedorDeCandidatos` reutilizada por las tres estrategias y el
  perfil, lista para la caché del incremento siguiente.
- [x] 1.5 Tests unitarios del motor (perfiles diferenciados, cold start, exclusiones, desempate),
  de contratos de los clientes (paginación, mapeo, errores) y de integración del endpoint con
  preferencias/vistas reales.
- [x] 1.6 Evaluación offline sobre el dataset de 1.500 eventos y las 300 personas sintéticas
  (`evaluacion_offline.py`), con métricas y ejemplos en el README.
- [x] 1.7 Contrato formalizado en `recommendations/engine` y documentación actualizada.
