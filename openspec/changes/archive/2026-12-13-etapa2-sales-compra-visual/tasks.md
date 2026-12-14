# Tasks

## 1. Datos del evento en la compra

- [x] 1.1 `DatosDeEvento` con `lugar` e `imagen_hero` opcionales y `datos_evento` los lee; verificar con el test del repositorio de compras y que el pedido a payments no cambie.
- [x] 1.2 `VistaCompra` lleva el `DatosDeEvento` (o `None`); verificar con los tests de `ActualizarCompra`.

## 2. Componentes compartidos

- [x] 2.1 Mover el banner, el talón compacto, `formatear_fecha` y `url_de_imagen` a `componentes_evento.py` y usarlos desde `mis_entradas.py`; los tests de mis entradas siguen pasando sin cambios de comportamiento.

## 3. La página

- [x] 3.1 Armar la vista de la compra: chip y color por estado, resumen con la cantidad de ítems y el total, textos y acciones de cada estado; verificar con tests unitarios de los cuatro estados, con sesión y de invitado.
- [x] 3.2 `compra.py` y el CSS según el mockup: banner, talones compactos, botón principal y link; el aviso del código de compra del invitado no cambia.
- [x] 3.3 Verificar en el navegador con el stack de Docker, en escritorio y celular: compra confirmada, pago pendiente y pago vencido.

## 4. Cierre

- [x] 4.1 README de sales (página de la compra).
- [x] 4.2 Suite de sales, `ruff check`, `ruff format --check` y `openspec validate etapa2-sales-compra-visual --strict`.
