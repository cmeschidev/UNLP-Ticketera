## ADDED Requirements

### Requirement: Cierre de venta una hora antes del inicio
La venta SHALL estar abierta solo desde `inicio_venta` y hasta 1 hora antes del inicio del
evento. Un evento que empieza en menos de 1 hora SHALL NOT ser elegible en ninguna estrategia.

#### Scenario: Evento inminente
- **WHEN** un evento empieza en 30 minutos y su venta ya abrió
- **THEN** no aparece en las recomendaciones

### Requirement: Afinidad histórica sin consultas por evento
La ventana de candidatos SHALL llegar hasta la compra más antigua del historial (acotada
por configuración), de modo que su afinidad puntúe sin una consulta por evento comprado. El
tope de candidatos SHALL contar solo eventos futuros.

#### Scenario: Compra anterior a 90 días
- **GIVEN** una compra de hace 120 días comparable en tipo y organizador
- **WHEN** se calculan los recomendados
- **THEN** esa afinidad puntúa en el ranking

### Requirement: Decaimiento temporal de las visualizaciones
Las visualizaciones de las últimas 24 horas SHALL pesar menos según su edad (vida media
12 h), tanto en la señal de tipo de «recomendados para vos» como en «porque viste».

#### Scenario: Vista reciente pesa más que una vieja
- **GIVEN** dos vistas comparables, una de hace 1 hora y otra de hace 23
- **WHEN** se calcula «porque viste»
- **THEN** la similitud con la reciente domina el orden

### Requirement: Avisos de degradación parcial
Los fallos parciales SHALL informarse en `avisos`: `sales_no_disponible` (sin historial ni
popularidad), `catalogo_parcial` (faltó una página), `candidatos_de_cache` (último barrido
conocido) y `populares_fallback_global` (sin eventos en la zona elegida).

#### Scenario: Página faltante de catalog
- **WHEN** la segunda página del listado falla
- **THEN** responde 200 con lo juntado y `catalogo_parcial` en `avisos`

#### Scenario: Populares sin eventos en la zona
- **WHEN** la zona elegida no tiene elegibles
- **THEN** «populares en tu zona» responde con la lista global y
  `populares_fallback_global` en `avisos`
