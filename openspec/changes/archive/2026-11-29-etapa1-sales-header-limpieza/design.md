# Design

## Context

El header de sales lo arma `encabezado(con_sesion, roles, reservas_pendientes, tiene_entradas,
siguiente)` en `services/sales/sales/presentation/pages/evento.py`. Acepta Vars de Reflex (cuando
se dibuja una página) o valores estáticos (en los tests), y en los dos casos arma la misma lista de
ítems: "Inicio", "Mis reservas" y "Mis entradas", más `menu_usuario()` de `ticketera-ui` al final.

`siguiente` dejó de usarse cuando el login pasó al menú de usuario compartido
(`etapa1-platform-menu-usuario`): la función lo descarta con `del siguiente`. Pese a eso, cada State
lo declara y lo carga en `on_load`:

| Página | State | Cómo calcula `siguiente` |
|---|---|---|
| `/eventos/[id]` | `EventoDisponibilidadState` (`evento.py`) | path + query con `urlsplit` |
| `/reservas/[id]` | `ReservaState` (`reserva.py`) | `self.router.url.path` |
| `/compra/[id]` | `CompraState` (`compra.py`) | `self.router.url.path` |
| `/entradas` | `EntradaState` (`entrada.py`) | constante `"/entradas"` |
| `/mis-entradas` | `MisEntradasState` (`mis_entradas.py`) | constante `"/mis-entradas"` |
| `/mis-reservas` | `MisReservasState` (`mis_reservas.py`) | constante `"/mis-reservas"` |

La `/` de sales (`inicio.py`) tiene su propio `encabezado()`, sin "Inicio" ni `siguiente`.

## Goals / Non-Goals

**Goals:**
- Que el header cumpla el requisito "Encabezado de las páginas de sales" de
  `specs/sales/service-base`.
- Que no quede código muerto relacionado con `siguiente` en las páginas de sales.

**Non-Goals:**
- Tocar `tiene_entradas`, la consulta de tickets de `_cargar_sesion_header`, el logo propio o
  `inicio.py`: quedan para `etapa1-sales-menu-usuario`, que depende de `ticketera-ui`.
- Cambiar el menú de usuario o cualquier cosa de `packages/ticketera-ui`.

## Decisions

1. **Quitar `siguiente` de la firma en vez de dejarlo opcional e ignorado.** La firma queda
   `encabezado(con_sesion=False, roles=None, reservas_pendientes=0, tiene_entradas=False)`. Todas las
   llamadas están dentro de sales (las seis páginas y los tests), así que no hay compatibilidad que
   cuidar. Alternativa descartada: dejar `siguiente=None` con un aviso de obsoleto. Agrega código sin
   que nadie lo llame.
2. **Los argumentos siguen siendo posicionales.** Las llamadas quedan
   `encabezado(X.con_sesion, X.roles, X.reservas_pendientes, X.tiene_entradas)`. Como se quita el
   último argumento, el orden de los demás no cambia, y el diff es mínimo. El issue 02 quitará
   `tiene_entradas`, también del final.
3. **"Inicio" se quita de las dos ramas** (Vars y estáticos), y la rama de Vars sigue armando sus
   ítems con `rx.cond`. Con valores estáticos y sin `customer`, la lista queda vacía y el `hstack`
   contiene solo `menu_usuario()`. No se agrega un caso especial.
4. **Se actualiza el docstring de `encabezado()`** para que no hable de "Inicio" ni de `siguiente`.
5. **Tests por lo que se ve, no por la estructura.** `test_encabezados.py` revisa el texto dibujado:
   "Inicio" no aparece en ningún caso (visitante, customer con todo y página dinámica), el logo lleva
   a `{CATALOG_UI_URL}/events` y el menú sigue siendo el último elemento. Un test revisa que ningún
   State de las seis páginas tenga el campo `siguiente` (`"siguiente" not in State.base_vars`), para
   que no vuelva.

Aspectos de arquitectura que la configuración del proyecto pide para cada change. En este no
cambia ninguno:

- **Servicios y bounded contexts:** solo sales, capa `presentation/pages`. No hay agregados ni
  eventos de dominio involucrados.
- **Contratos, endpoints y roles:** no se agregan ni cambian APIs ni eventos. Los roles que se usan
  para decidir qué ítems mostrar (`customer`) son los mismos que hoy.
- **Otros servicios:** no se suman ni se quitan llamadas. El header sigue fallando en silencio si
  identity no responde.
- **Caché y concurrencia:** no aplica. No hay datos cacheados ni agregados que se modifiquen.
- **docker-compose:** sin contenedores, puertos, healthchecks ni datos demo nuevos. Basta con
  reconstruir la imagen de sales.

## Risks / Trade-offs

- [Un State de otro módulo o un test todavía pasa `siguiente`] → falla con `TypeError` al importar
  o compilar la página. Lo detectan `test_pages.py` y los `test_pagina_*.py`, que compilan las seis
  páginas. Además, se busca `siguiente` en `services/sales` antes de cerrar.
- [Reflex conserva en el navegador estado viejo con el campo `siguiente`] → no rompe nada. Al
  reconstruir la imagen, el frontend nuevo no lo referencia.
- [Hasta el issue 02, el header de sales sigue distinto del resto (logo propio y "Mis entradas" en el
  header)] → aceptado. Ese trabajo espera a `ticketera-ui`.

## Migration Plan

Sin migraciones ni datos. Se despliega reconstruyendo la imagen de sales
(`docker compose up --build`). El rollback es revertir el commit (ver proposal, "Rollback").
