## Context

Incrementos previos: localidad estructurada y filtros en catalog; historial y vendidos por
evento en sales con el rol `sales:recommendations_reader`; servicio `recommendations` con
preferencias y vistas persistidas. El diseño aprobado pide un motor híbrido determinista con
tres estrategias y ponderaciones normalizadas por señal disponible, sin caché todavía.

## Decisiones

- **Señales normalizadas a [0,1], ausentes excluidas.** Cada estrategia suma
  `peso × señal / Σ pesos disponibles`. Una señal sin datos (sin historial, sales caído, sin
  zona) no vale 0: no participa. Esto vuelve comparables usuarios con distinto nivel de
  información y permite degradar sin reescribir fórmulas.
- **Pesos** (en `Pesos`, un solo lugar):
  - Populares: popularidad 0,70 · localidad 0,20 · proximidad temporal 0,10.
  - Recomendados: historial-tipo 0,25 · historial-zona 0,15 · preferencias-tipo 0,15 ·
    popularidad 0,15 · historial-organizador 0,10 · preferencias-zona 0,10 · vistas-tipo 0,10.
  - Porque viste: tipo 0,40 · localidad 0,25 · lugar 0,20 · organizador 0,15 (similitud contra
    cada semilla, manda la mejor).
- **Zona explícita manda.** `provincia`/`ciudad` de la consulta reemplazan la guardada; en
  populares la zona filtra duro (con fallback global si no queda nada en la zona).
- **Una sola pasada a catalog.** `ProveedorDeCandidatos.obtener_eventos(desde, maximo)` pagina
  de a 100 desde `hoy − ventana_perfil_dias` (90 por defecto): la misma lista sirve de
  candidatos futuros y de mapa para resolver tipo/organizador/zona de compras y vistas, sin
  pedidos por candidato ni por evento del perfil. La abstracción es el punto de inserción de
  la caché del incremento siguiente.
- **Degradación asimétrica.** Catalog es imprescindible (sin candidatos no hay respuesta):
  503. Sales aporta señales: su caída se degrada con `avisos: ["sales_no_disponible"]` y
  renormalización. El token de servicio propio nunca pide historial de un usuario.
- **Motivos desde señales reales.** Solo se explican señales con aporte > 0, ordenadas por
  contribución (máx. 3): entradas vendidas, tipo ya comprado/preferido, zona, similitud con el
  evento semilla. Nada de texto prearmado por estrategia.
- **Comparación de textos para puntuar** sin mayúsculas ni tildes (la API de catalog filtra
  sin tildes; el motor puntúa un poco más permisivo, documentado en el README).

## Evaluación offline (resumen)

`evaluacion_offline.py`: 1.500 eventos × 300 personas sintéticas; compras/vistas simuladas con
semilla desde los gustos declarados de cada persona, distinguiendo la línea base «solo
preferencias guardadas» del motor completo; vendidos pseudoaleatorios con semilla. Resultados
de la corrida de esta entrega: **P@5 0,207 (completo) vs 0,142 (solo preferencias)**;
Hit@5 0,430 vs 0,360; top-1 en la provincia de la persona 0,520; «porque viste» top-1 con
mismo lugar/organizador 0,810. Limitaciones: las compras simuladas derivan de los mismos
gustos que definen lo «relevante» (medida relativa entre configuraciones, no precisión
absoluta), y los géneros `fiesta/*`/`cultura/*` del dataset no tienen tipo de catalog, por lo
que esas personas puntúan sin señal de tipo.
