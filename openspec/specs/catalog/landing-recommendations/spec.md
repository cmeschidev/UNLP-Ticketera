# catalog/landing-recommendations Specification

## Purpose
Define la presentaci?n de recomendaciones, la exploraci?n por zona y los flujos de preferencias y vistas en la landing de Catalog.

## Requirements

### Requirement: Columna de recomendaciones en la landing
La landing `/events` SHALL mostrar, debajo del carrusel y a la izquierda en pantallas
anchas, una columna con los bloques «Populares en tu zona», «Recomendados para vos» y
«Porque viste…» del motor de recommendations, consumido server-side con la cookie de sesión
si la hay. Cada tarjeta SHALL mostrar miniatura, nombre, localidad, fecha y motivo, y SHALL
NOT mostrar puntajes. Los bloques sin resultados SHALL ocultarse.

#### Scenario: Anónimo ve populares
- **WHEN** una persona sin sesión abre `/events`
- **THEN** ve «Eventos populares» sin zona o «Populares en tu zona» con una zona elegida, con
  tarjetas con motivo cuando hay señal justificable, sin pedir login

#### Scenario: Sin búsqueda no cambia el buscador
- **WHEN** la landing tiene `q`, `desde` o `hasta` en la URL
- **THEN** no se monta la columna y el buscador se comporta como siempre

### Requirement: Zona elegible sin sesión y preferencias con sesión
La columna SHALL permitir elegir provincia y ciudad sin autenticación, y SHALL ofrecer el
modal de preferencias (localidad y tipos) solo a usuarios con sesión, persistiendo contra
recommendations y recargando las recomendaciones al guardar.

#### Scenario: Elegir zona sin cuenta
- **WHEN** un visitante elige una provincia y una ciudad y confirma
- **THEN** las recomendaciones se recalculan para esa zona

#### Scenario: Guardar preferencias
- **WHEN** un usuario con sesión guarda localidad y tipos desde el modal
- **THEN** quedan persistidas y la columna se recarga con ellas

### Requirement: Registro de visualizaciones al ingresar al evento
Al hacer clic en un evento con sesión, la landing SHALL registrar la visualización en
recommendations antes de navegar al detalle, sin bloquear la navegación si el registro falla.
Sin sesión SHALL NOT registrar nada.

#### Scenario: Clic con sesión
- **WHEN** un usuario con sesión abre un evento desde la grilla, el carrusel o la columna
- **THEN** se registra la vista de ese evento y se navega a su detalle

### Requirement: Degradación visible sin bloquear el catálogo
Si recommendations no responde, la landing SHALL seguir mostrando el catálogo y la columna
SHALL avisar en texto comprensible; los fallos parciales del motor (fallback geográfico,
personalización no disponible) SHALL mostrarse como avisos junto a los bloques.

#### Scenario: Recommendations caído
- **WHEN** el motor no responde al cargar la landing
- **THEN** el catálogo se ve completo y la columna muestra «No pudimos cargar las
  recomendaciones en este momento»

### Requirement: Pestañas móviles catálogo/recomendaciones
En pantallas de hasta 900 px la landing SHALL mostrar dos pestañas («Próximos eventos» y
«Para vos») debajo del carrusel, con el catálogo visible por defecto, sin desplazamiento
horizontal y preservando la zona elegida y las preferencias al alternar. Al desplazarse,
las pestañas SHALL pegarse bajo el encabezado sticky (sin fila adicional) y al volver arriba
SHALL recuperar su posición original, conservando la pestaña seleccionada.

#### Scenario: Pantalla chica con pestañas
- **WHEN** el ancho es ≤ 900 px y se toca «Para vos»
- **THEN** se ven las recomendaciones en el lugar del catálogo, conservando la zona elegida

### Requirement: Encabezado móvil compacto y sticky
El encabezado SHALL permanecer sticky en móvil, con altura reducida (logo, usuario y
buscador) y los filtros de fecha dentro de un desplegable «Filtros». En pantallas anchas la
columna SHALL ocupar unos 300 px a la izquierda, debajo del carrusel, sin deformar las
tarjetas existentes.

#### Scenario: Encabezado móvil compacto
- **WHEN** el ancho es ≤ 720 px
- **THEN** el encabezado sigue sticky con logo, usuario y buscador, y las fechas se despliegan
  desde «Filtros»

### Requirement: Carrusel con rotación automática
El carrusel del hero SHALL rotar cada 2,5 segundos con transición horizontal de 600 ms,
navegación circular animada en ambos sentidos sin saltos visibles (slides clonados en los
extremos) y puntos indicadores, conservando flechas, arrastre y teclado. SHALL pausar sin
reiniciar la posición durante hover, foco, contacto táctil y arrastre, reanudando desde la
posición actual, y SHALL respetar `prefers-reduced-motion` (sin rotación automática ni
transición).

#### Scenario: Rotación y pausa
- **WHEN** pasan 2,5 segundos sin interacción
- **THEN** avanza un slide; al pasar el puntero, tocar o enfocar el carrusel, la rotación se
  pausa conservando la posición

#### Scenario: Movimiento reducido
- **WHEN** el sistema prefiere movimiento reducido
- **THEN** no hay rotación automática y los pasos son instantáneos

### Requirement: Localidades y textos de la columna
Los selectores de zona SHALL combinar la base de provincias y ciudades argentinas con las
localidades de todos los eventos publicados (no solo de la página cargada); las ciudades SHALL
depender de la provincia elegida. El título general SHALL ser «Recomendaciones»; el bloque de populares SHALL ser
«Eventos populares» sin zona elegida o guardada y «Populares en tu zona» con ella. Las
fechas SHALL mostrarse localizadas (p. ej. «21 dic 2026»).

#### Scenario: Sin datos estructurados
- **WHEN** ningún evento publicado tiene provincia/ciudad cargadas
- **THEN** los selectores conservan «Todas» y las opciones de la base de localidades; el resto
  de la landing funciona igual

#### Scenario: Volver desde la búsqueda
- **WHEN** hay resultados de búsqueda
- **THEN** «Volver a todos los eventos» restaura la landing y limpia los filtros
