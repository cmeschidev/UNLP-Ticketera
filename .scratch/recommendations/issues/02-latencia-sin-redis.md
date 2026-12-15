# Acotar la degradación de Recommendations sin Redis

Status: done

El fallback conserva resultados pero puede superar el timeout del consumidor. Investigar
el tiempo total de las operaciones (incluido DNS) y las escrituras de contadores a mejor
esfuerzo. Acordar el objetivo de latencia antes de proponer cambios.

## Comments

- 2026-12-14: `needs-triage`. En QA, HTTP 200 en 27,56 s con Redis detenido; otra solicitud
  agotó 22 s. Tras recuperar Redis, HTTP 200 en 0,06 s y caché repoblada. Ver
  [validación final](../../../docs/validacion-recommendations-etapa2.md).
- 2026-12-14 (cierre de la Etapa II): triage hecho. Objetivo acordado: con Redis caído, recommendations responde en menos de 2 s, con timeouts cortos de conexión y de operación hacia Redis y los contadores escritos a mejor esfuerzo, sin esperar. Es obligatorio para cerrar la Etapa II.
- 2026-12-14: done con el change `etapa2-recommendations-cache-sin-redis` (PR #296). Cada operación
  con Redis tiene un plazo total de 0,5 s, DNS incluido; el breaker prueba con una sola operación al
  reabrir; los contadores viajan con la lectura y las escrituras no se esperan. En Docker, con 10
  solicitudes simultáneas: máximo 1,09 s con Redis detenido y 0,45 s con Redis pausado (antes, más de
  60 s y entre 14 y 22 s).
