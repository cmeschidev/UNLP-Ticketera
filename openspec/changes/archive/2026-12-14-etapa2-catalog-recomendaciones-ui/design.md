## Context

La landing `/events` de catalog es Reflex con clases `tk-*` compartidas (`assets/styles`),
carga los eventos directamente con el caso de uso `ListarEventos` (sin HTTP interno) y valida
la cookie solo para el encabezado. El detalle del evento vive en sales: catalog no tiene
página de detalle propia. El motor expone `GET /api/v1/recommendations` con sesión opcional,
preferencias con `GET`/`PUT /api/v1/preferencias` y registro con `POST /api/v1/vistas`.

## Decisiones

- **Consumo server-side desde el backend de Reflex**, nunca desde el navegador: el estado
  pide a `RECOMMENDATIONS_API_URL` reenviando la cookie de sesión tal cual (mismo patrón que
  «Mis reservas» contra sales). Anónimo: sin cookie, el motor responde cold start.
- **La columna va en el estado de la landing, sin tocar el buscador**: con búsqueda activa
  no se monta. Los selectores de zona se pueblan con las localidades de los eventos ya
  cargados (provincia → ciudades), sin un catálogo de localidades nuevo.
- **La visualización se registra en el click** de cualquier tarjeta (boleto, carrusel o
  recomendación): no hay detalle en catalog al que engancharla. El registro es best-effort
  con timeout corto y nunca bloquea la navegación (sin sesión ni siquiera se intenta).
- **Degradación sin romper la landing**: si recommendations no responde, la columna muestra
  un aviso breve y el catálogo carga igual; los avisos del motor se traducen a texto visible
  (fallback geográfico, personalización no disponible). Los puntajes nunca llegan a la UI:
  la tarjeta muestra solo el primer motivo.
- **Layout con las clases existentes**: `.tk-landing__con-reco` (300 px + resto) en desktop y
  una sola columna con la recomendación debajo en ≤ 900 px; las tarjetas reutilizan la
  estética oscura y los assets compartidos.

## Fuera de alcance

Cambiar el buscador, el carrusel o los boletos; página de detalle propia en catalog; y
cualquier dato de ejemplo en la interfaz.
