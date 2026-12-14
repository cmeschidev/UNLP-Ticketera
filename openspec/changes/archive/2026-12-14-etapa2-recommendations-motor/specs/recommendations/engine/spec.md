## ADDED Requirements

### Requirement: Tres estrategias con ponderaciones normalizadas
`GET /api/v1/recommendations` SHALL devolver `populares_en_tu_zona`, `recomendados_para_vos` y
`porque_viste`, cada una con puntaje normalizado [0,1] y motivos derivados de las señales que
aportaron. Las ponderaciones SHALL estar centralizadas en un único lugar y normalizarse por
señal disponible: una señal ausente no penaliza. La localidad explícita de la consulta SHALL
mandar sobre la guardada; sin sesión SHALL responder en modo cold start y un token de servicio
SHALL tratarse como anónimo.

#### Scenario: Populares en la zona elegida
- **GIVEN** una zona elegida y ventas de sales
- **WHEN** se piden las recomendaciones
- **THEN** «populares» ordena por entradas vendidas dentro de la zona, con la proximidad
  temporal como señal menor

#### Scenario: Recomendados para un comprador de jazz
- **GIVEN** un usuario con compras de jazz, preferencia de tipo jazz y una vista reciente
- **WHEN** se piden las recomendaciones con sesión
- **THEN** «recomendados para vos» prioriza eventos de jazz y explica con motivos de historial,
  preferencias y popularidad

#### Scenario: Porque viste con contexto explícito
- **GIVEN** un `evento_id` de contexto
- **WHEN** se piden las recomendaciones
- **THEN** «porque viste» prioriza similitud de tipo, localidad, lugar y organizador con ese
  evento, y el propio contexto no aparece

#### Scenario: Cold start anónimo
- **WHEN** no hay sesión, preferencias ni historial
- **THEN** responde 200 con populares por ventas/proximidad y «porque viste» vacía, sin
  inventar señales personales

### Requirement: Exclusiones y determinismo
El motor SHALL excluir eventos pasados, con la venta aún no abierta y ya comprados por el
usuario, e SHALL incluir los del día actual cuyo inicio sea futuro y la venta esté abierta. El
orden SHALL ser determinista: puntaje desc, inicio asc, nombre asc, id asc.

#### Scenario: Evento de hoy con venta abierta
- **WHEN** un evento empieza hoy más tarde y su venta ya abrió
- **THEN** puede aparecer en las estrategias

#### Scenario: Comprado, pasado o sin venta abierta
- **WHEN** el evento ya fue comprado, ya pasó o su `inicio_venta` es futuro
- **THEN** no aparece en ninguna estrategia

### Requirement: Consumo por API con degradación controlada
El motor SHALL reutilizar las pasadas paginadas de Catalog en las tres estrategias y el
perfil, sin consultar por candidato ni leer bases ajenas. Historial y vendidos SHALL
obtenerse de Sales con token de servicio. Ante una caída de Catalog, SHALL usar una copia
utilizable según `recommendations/cache` o responder 503. Ante una caída de Sales, SHALL
omitir esas señales y avisar `sales_no_disponible`.

#### Scenario: La zona no aporta suficientes datos
- **GIVEN** una zona explícita
- **WHEN** no hay candidatos elegibles o falta el evento de contexto
- **THEN** el motor puede sumar una pasada global reutilizada por todas las estrategias

#### Scenario: Sales caído
- **WHEN** sales no responde ni el historial ni las estadísticas
- **THEN** responde 200 con `avisos: ["sales_no_disponible"]`, sin popularidad ni afinidad de
  compras, y el resto de las señales renormalizadas

#### Scenario: Catalog caído sin copia utilizable
- **WHEN** catalog no responde el listado y no hay un barrido reciente utilizable
- **THEN** responde 503 sin estrategias
