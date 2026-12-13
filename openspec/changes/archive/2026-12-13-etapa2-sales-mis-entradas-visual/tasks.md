# Tasks

## 1. Catalog: lugar e imágenes en la consulta individual

- [x] 1.1 `EventoPublicadoOut` suma `lugar`, `imagen_hero` e `imagen_tile` (las dos rutas nulas si el evento no tiene); verificar con los tests del contrato de la consulta.

## 2. Sales: guardar el lugar y las imágenes

- [x] 2.1 Migración: `lugar`, `imagen_hero` e `imagen_tile` nulas en `estado_venta_evento`; verificar ida y vuelta con el test de migraciones.
- [x] 2.2 `ConfiguracionDeVenta` con los tres campos opcionales, validando las rutas con la misma expresión que catalog (inválida → nula con aviso); verificar con tests unitarios.
- [x] 2.3 Mapeo del listado y de la consulta individual (campos con `get`, tolerante a un catalog anterior) y el repositorio los guarda y actualiza como dato descriptivo; verificar con tests de sincronización (creado, actualizado al cambiar el lugar, sin cambios, catalog sin los campos).

## 3. Sales: la página

- [x] 3.1 `TicketVista` suma lugar, imágenes y fin del evento; la consulta de tickets del usuario los trae.
- [x] 3.2 Armar la vista de la página: destacado, próximos y pasados con el orden y la cuenta regresiva del design (hora de Argentina, reloj inyectable); verificar con tests unitarios de la agrupación y de los textos ("Hoy", "Mañana", "Faltan N días", "Finalizado").
- [x] 3.3 `mis_entradas.py` y el CSS según el mockup: imagen con la URL de catalog y la inicial como respaldo (también ante una imagen que no carga), desplegables, pasados atenuados; la página sin tickets no cambia.
- [x] 3.4 Verificar en el navegador con el stack de Docker: un evento con imágenes, uno sin imágenes, uno pasado y el estado sin tickets. (Verificados en el navegador el destacado con su banner, en escritorio y celular, y la lista de próximos con una segunda compra del cliente demo. El evento sin imagen y el pasado no se pueden armar con la semilla: quedan cubiertos por los tests de la página.)

## 4. Cierre

- [x] 4.1 README de sales (mis entradas) y mockup en `docs/mockups/sales/`.
- [x] 4.2 Suites de catalog y sales, `ruff check`, `ruff format --check` y `openspec validate etapa2-sales-mis-entradas-visual --strict`.
