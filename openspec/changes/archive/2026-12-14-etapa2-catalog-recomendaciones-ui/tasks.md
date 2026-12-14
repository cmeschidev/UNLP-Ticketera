# Tasks

- [x] 1.1 Verificaciones previas: bucket semanal de la clave de candidatos en recommendations;
  vigencia de resultados acotada por TTL y permisos del endpoint de estadísticas revisados.
- [x] 1.2 Columna lateral de recomendaciones en la landing (300 px bajo el carrusel, grilla
  adaptada), tres bloques con tarjetas compactas y motivos, sin puntajes.
- [x] 1.3 Selector de provincia/ciudad sin sesión y modal de preferencias solo con sesión.
- [x] 1.4 Registro de visualizaciones al hacer clic en un evento con sesión, antes de navegar.
- [x] 1.5 Avisos de fallback/degradación, estados de carga y layout responsive sin scroll
  horizontal; buscador y carrusel sin cambios.
- [x] 1.6 Tests de integración de la interfaz: anónimo y autenticado, zona, preferencias,
  visualizaciones y degradación.
- [x] 1.7 Documentación de la landing actualizada. La estrategia híbrida ya está registrada
  en el ADR-0005, integrado por Platform.
- [x] 1.8 Ajustes de la validación visual: carrusel con rotación automática (4 s, transición
  400 ms, circular, pausa en interacción, `prefers-reduced-motion`) y puntos indicadores;
  localidades desde el repositorio de catalog (no solo la página cargada); título
  «Recomendaciones» y «Eventos populares» sin zona; fechas localizadas; «Volver a todos los
  eventos» sobre los resultados; pestañas móviles (≤ 900 px) y encabezado móvil compacto con
  «Filtros» desplegable, manteniendo el sticky.
- [x] 1.10 Pendientes de la auditoría: pestañas móviles pegajosas bajo el encabezado sticky
  (vuelven a su lugar al subir), carrusel a 2,5 s/600 ms con wrap animado sin saltos y pausa
  táctil sin reiniciar posición (incl. restauración entre re-inicializaciones), icono de
  papelera para limpiar, ciudad libre fuera de la lista en preferencias y recuperación del
  resumen «Tus intereses» al cargar con sesión. Verificado en navegador real (Edge +
  puppeteer-core) contra el CSS/JS reales.
- [x] 1.9 Correcciones de la segunda validación manual: selectores siempre funcionales
  (base de provincias/ciudades argentinas + localidades publicadas, ciudades dependientes de
  la provincia; preferencias personales aceptan cualquier localidad); resumen persistente
  «Tus intereses» desde el servidor con edición y limpieza confirmada (PUT con nulos, sin
  tocar historial ni vistas, con invalidación y recálculo); confirmación visible de guardado;
  exploración temporal independiente («Volver a mi zona» / «Ver todas las localidades»);
  escritorio al 96 % (máx. 1800 px), columna de 320 px con scroll propio y grilla de
  3 columnas (4 en pantallas grandes).
