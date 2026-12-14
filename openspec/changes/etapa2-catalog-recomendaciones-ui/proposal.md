## Why

El motor de recommendations ya responde por API (incrementos 4 y 5), pero la landing pública
de catalog no lo muestra: no hay forma de que una persona vea «Populares en tu zona»,
«Recomendados para vos» o «Porque viste…» sin abrir otra interfaz.

## What Changes

- Columna lateral izquierda (300 px) en la landing `/events`, **debajo del carrusel**, con la
  grilla principal adaptada al espacio restante sin deformar los boletos existentes.
- Tres bloques verticales con tarjetas compactas (miniatura, nombre, localidad, fecha y
  motivo; nunca puntajes internos). Los bloques sin resultados no se muestran.
- Selector de provincia y ciudad usable **sin sesión**; la zona explícita manda sobre la
  guardada (la resuelve el motor).
- Modal «Mis preferencias» solo con sesión (provincia, ciudad y selección múltiple de tipos),
  contra `GET`/`PUT /api/v1/preferencias` de recommendations.
- Al hacer clic en un evento con sesión se registra la visualización (`POST /api/v1/vistas`)
  antes de navegar al detalle (que vive en sales).
- Hallazgos explícitos: aviso de fallback geográfico y de personalización no disponible;
  estados de carga; si recommendations falla, la columna avisa sin bloquear el catálogo.
- En pantallas chicas la columna va debajo del catálogo, sin desplazamiento horizontal.
- Con búsqueda activa la columna no aparece: el comportamiento del buscador no cambia.

Verificaciones previas de la caché (incremento 5), ya reflejadas en el código: la clave de
candidatos se buchea por semana (el `desde` exacto fragmentaba la entrada por la compra más
antigua de cada usuario); la vigencia de resultados está acotada por el TTL de 60 s (una
compra recién hecha puede tardar hasta ese TTL en dejar de recomendarse: no hay señal de
invalidación desde sales); el endpoint de estadísticas exige `admin` o
`recommendations:stats_reader`, rol que ningún cliente trae aprovisionado hoy (el simulador
usa la cuenta admin, como prevé el ADR-0003).
