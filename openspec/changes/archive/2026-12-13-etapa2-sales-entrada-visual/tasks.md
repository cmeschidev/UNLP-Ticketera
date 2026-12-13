# Tasks

## 1. sales: presentación

- [x] 1.1 `mostrar` arma la vista de la entrada: inicial, fecha con `formatear_fecha`, lugar, URL de `imagen_hero`, ubicación con el formato de los talones, chip (texto y clase) por estado y si la entrada sigue válida; tests unitarios con entrada numerada, general, sin imagen, cancelada, devuelta y estado desconocido.
- [x] 1.2 "Copiar": evento que copia el código con `rx.set_clipboard`, pone `copiado` y lo vuelve a `False` a los 2 s, también si se toca dos veces; tests del State.
- [x] 1.3 `entrada.py` y el CSS (`tk-ticket*`, `tk-me-chip--aviso`, banner atenuado) según el mockup: banner, ticket con línea de corte, código en dos partes, acciones; el invitado no ve "Ver mis entradas"; tests de render.

## 2. Verificación

- [x] 2.1 Actualizar los tests existentes de `/entradas` al nuevo formato ("Fila D · Asiento 6", "Ver mis entradas").
- [x] 2.2 Verificar en el navegador con el stack de Docker, en escritorio y celular: una entrada válida, "Copiar" y la vuelta a la compra.

## 3. Cierre

- [x] 3.1 README de sales (página `/entradas`).
- [x] 3.2 Suite de sales, `ruff check`, `ruff format --check` y `openspec validate etapa2-sales-entrada-visual --strict`.
- [x] 3.3 Desde un clon limpio y solo con Docker, `docker compose up --build` levanta todo y `/entradas` funciona como dice el README.
