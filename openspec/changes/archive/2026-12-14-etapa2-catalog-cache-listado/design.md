## Context

ADR-0003 y el issue 02 de `.scratch/estrategia-de-cache` fijan qué cachear, la clave, el TTL, la
invalidación por versión, el header y las estadísticas. Sales ya implementó la base de su caché en
`sales/infrastructure/cache_inventario.py` (`CorteDeCache`, `EjecutorConPlazo`), medida en Docker con
Redis caído.

## Goals / Non-Goals

**Goals:** cachear el listado público (API, landing y polling de sales, que usan el mismo caso de uso)
sin cambiar su contrato; que publicar se vea en la lectura siguiente; que sin Redis el listado
responda igual desde la base.

**Non-Goals:** cachear la consulta de un evento por id (la usa sales para sincronizar); extraer un
paquete común de caché; caché HTTP en un CDN.

## Decisions

- **D1. Se cachea el `ResultadoListado`**, no la respuesta HTTP, porque la landing usa el caso de uso
  directo. Se serializa a JSON con los campos del `Evento` y sus sectores (fechas en ISO, precio como
  texto).
- **D2. Clave**: `catalog:cache:eventos:v<N>:p<page>:s<size>:<filtro>`, donde `<filtro>` es `todos`
  o un hash corto de los filtros ya normalizados. La versión vive en `catalog:cache:eventos:version`.
- **D3. Un viaje por lectura**: un script de Lua lee la versión, la copia de esa versión e incrementa
  el contador de aciertos o fallos. Devuelve la versión para que la escritura use la misma: si alguien
  publica en el medio, la escritura queda en la versión vieja y nadie la lee.
- **D4. Escritura en segundo plano** con `EjecutorConPlazo.lanzar`; sin lugar libre se descarta.
  Sin versión conocida (Redis no respondió la lectura) no se escribe.
- **D5. Suba de versión con plazo**: `INCR` esperado hasta 0,5 s, después del commit y antes de
  `notificar_publicacion`, en la API y en la página del owner. Con el corte abierto o un error, se
  loguea y se sigue.
- **D6. Interruptor**: con la caché apagada el container usa `SinCacheDeListado`, que nunca toca Redis,
  y avisa con `cache_deshabilitada` al crearla.
- **D7. Base copiada de sales** (`CorteDeCache`, `EjecutorConPlazo`) dentro de catalog, para que el PR
  toque solo este servicio.

## Risks / Trade-offs

- Un cliente HTTP puede mostrar su copia hasta 10 s por `max-age` → lo acepta el ADR-0003.
- Si Redis está caído al publicar y vuelve antes de 60 s, puede quedar una copia vieja hasta que
  venza → el TTL lo corrige.
- Solo publicar sube la versión. Si en el futuro un publicado se edita o despublica, ese caso de uso
  también tiene que subirla (consecuencia ya escrita en el ADR).
