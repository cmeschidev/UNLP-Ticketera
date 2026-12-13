# Design

## Context

- `EntradaState.on_load` consulta la entrada con `ConsultarTickets.por_codigo`, que devuelve un
  `TicketVista`. Desde `etapa2-sales-mis-entradas-visual`, `TicketVista` ya trae `evento_lugar`,
  `evento_imagen_hero` y `evento_imagen_tile`.
- `mostrar(s, t)` copia la entrada al State: evento, fecha (`_fecha`), hora de fin (`_hora`),
  sector, lugar ("Fila A, asiento 1"), estado (`TEXTOS_ESTADO`), precio, código y orden.
- `componentes_evento.py` (de `etapa2-sales-compra-visual`) tiene `banner_evento`, `imagen_evento`,
  `formatear_fecha`, `url_de_imagen`, `inicial` y `ubicacion`, que usan `/mis-entradas` y la compra.
- Afecta solo a la interfaz de sales (contexto de ventas). No hay agregados, eventos de dominio,
  endpoints, contratos con otros servicios ni datos en caché nuevos.

## Goals / Non-Goals

**Goals:** que el detalle de una entrada se vea como el resto de las páginas del cliente, que el
código se lea y se copie fácil, también en celular, y que una entrada que ya no sirve se note.

**Non-Goals:** un QR o un código para escanear en el ingreso; agregar el evento al calendario;
cambiar el acceso, la consulta o la API; rediseñar "Entrada no encontrada" o el aviso de base no
disponible.

## Decisions

- **Mismo banner.** `entrada.py` usa `banner_evento` con `imagen_hero`, el nombre, la fecha de
  inicio con `formatear_fecha` ("Mar 22/12/2026 · 21:00 h") y el lugar. Se deja de mostrar la hora
  de fin: el "a 00:00 h" confundía y ninguna otra página la muestra.
- **Chip por estado.** Los mismos textos y colores que los talones (`TEXTOS_ESTADO`), con las
  clases del chip de la compra: `VALIDO` → "Válida" verde (`tk-me-chip--exito`), `CANCELADO` →
  "Cancelada" gris (`--neutro`), `DEVUELTO` → "Devuelta" naranja (una clase nueva,
  `tk-me-chip--aviso`). Un estado desconocido se muestra crudo y en gris.
- **El ticket.** Un componente nuevo en `entrada.py` (no se comparte: solo lo usa esta página), con
  clases `tk-ticket*` en el CSS compartido: grilla de tres datos arriba, línea de corte punteada con
  muescas hechas con pseudo-elementos, y el bloque del código abajo. En celular, el sector ocupa
  una fila y la ubicación y el precio van lado a lado.
- **El código en celular.** Se muestra en dos partes, cortado por el guion del medio (los primeros
  tres grupos y los dos últimos), en dos `span` que en escritorio van en la misma línea y en celular
  uno debajo del otro. Así no se corta en cualquier carácter.
- **"Copiar".** `rx.set_clipboard(codigo)` del lado del navegador y un estado `copiado` en el
  State que vuelve a `False` a los 2 s con un evento en segundo plano. Copiar de nuevo mientras dice
  "Copiado" copia otra vez y reinicia la espera. El código ya está en la página, así que copiarlo no
  lo manda a ningún lado: sigue sin ir en la URL ni en la bitácora.
- **Entrada que ya no es válida.** Con `CANCELADO` o `DEVUELTO`, el banner lleva una clase que lo
  atenúa, el ticket se muestra compacto y con opacidad baja, el código tachado, sin "Copiar", y
  debajo "Esta entrada ya no es válida para ingresar.".
- **Acciones.** "Ver la compra" como botón (`/compra/{orden_id}`), "Ver mis entradas" como link solo
  con sesión, y "Compra #N" a la derecha, más chico.

## Roles y servicios

- Roles: los mismos de hoy (dueño por sesión o por cookie de invitado, o `admin`).
- No hay llamadas nuevas a otros servicios. Las imágenes se piden a la interfaz de catalog
  (`CATALOG_UI_URL`) desde el navegador; si no cargan, el banner muestra la inicial, como en
  `/mis-entradas`.

## Docker

Sin contenedores, puertos ni datos de demo nuevos: se reconstruye `sales` con
`docker compose up -d --build sales`.

## Risks / Trade-offs

- **Portapapeles:** `navigator.clipboard` exige un contexto seguro; `localhost` cuenta como seguro,
  pero en otro host sin HTTPS "Copiar" puede no funcionar. El código sigue visible y se puede
  seleccionar a mano.
- **Sin hora de fin:** se pierde un dato que hoy está. Si hace falta, puede volver como texto
  secundario sin cambiar el diseño.
