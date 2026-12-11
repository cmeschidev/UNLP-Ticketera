# Spec: un admin no es cliente

Status: done

Etapa I (roles de negocio). Surge de probar `etapa1-sales-header-limpieza` con
`admin@ticketera.local` y de una sesión de `/opsx:explore` del 2026-11-29. Toca tres servicios, así
que son tres changes, uno por servicio (ver "Issues").

## Problem Statement

En `docs/requerimientos.pdf`, administradores y clientes son tipos de usuario distintos: los clientes
compran tickets y los administradores hacen la gestión, el mantenimiento y las tareas operativas.
Pero hoy un admin puede comprar entradas:

- Los roles se suman: toda cuenta nace con `customer` (`identity/user-accounts`, "Registro de
  clientes") y `admin` o `event_owner` se agregan arriba.
- El admin inicial se crea con `admin` y `customer` (`identity/user-accounts`, "Admin inicial").
- Sales autoriza la compra por el rol `customer` del token, así que un admin con `customer` reserva y
  paga como cualquier cliente.

## Solution

Un usuario no puede tener `admin` y `customer` a la vez. Identity, que es el único que asigna roles,
hace cumplir la regla al asignar y al revocar `admin`:

```
                 asignar admin
                 (quita customer, publica RolAsignado(admin)
                  y RolRevocado(customer))
   +------------+  ------------------------------->  +---------+
   | [customer] |                                    | [admin] |
   +------------+  <-------------------------------  +---------+
     compra          revocar admin                    no compra
     ve sus          (devuelve customer, publica      ve sus entradas
     entradas         RolRevocado(admin) y            anteriores
                      RolAsignado(customer))          (historial)

   invariante: nunca [admin, customer]  y  nunca [ ] (sin roles)

   event_owner es independiente y se conserva en los dos sentidos:
   [customer, event_owner] <--> [admin, event_owner]
```

Lo que compró un usuario antes de ser admin sigue siendo suyo: puede ver sus entradas como
historial, pero no comprar más. "Mis entradas" va en el menú de usuario para `customer` y `admin`:

```
   customer                    admin                       event_owner + customer
  +-------------------+       +-------------------+       +-------------------+
  | Mis entradas      |       | Mis entradas      |       | Mis entradas      |
  | ----------------- |       | ----------------- |       | ----------------- |
  | Perfil            |       | Servicios         |       | Perfil            |
  | Cerrar sesion     |       |   Identity        |       | Cerrar sesion     |
  +-------------------+       |   Catalogo        |       +-------------------+
                              |   Ventas          |
                              |   Pagos           |
                              |   Notificaciones  |
                              | ----------------- |
                              | Perfil            |
                              | Cerrar sesion     |
                              +-------------------+
```

## Decisions

Confirmadas con el usuario el 2026-11-29:

- **D1.** Un usuario no puede tener `admin` y `customer` a la vez. Un admin no compra entradas.
- **D2.** Asignar `admin` quita `customer` en la misma operación. Se puede hacer aunque el usuario
  tenga entradas compradas.
- **D3.** Revocar `admin` devuelve `customer`, para que el usuario pueda seguir usando la plataforma.
  Ninguna cuenta queda sin roles.
- **D4.** El admin ve las entradas que compró antes como historial, solo lectura. No puede reservar
  ni pagar.
- **D5.** `event_owner` es independiente: se conserva al pasar a `admin` y al dejar de serlo.
- **D6.** No se tocan los permisos de catalog. Como plantea `etapa1-catalog-gestion-eventos`, el admin
  supervisa, edita y publica cualquier evento, pero para crear eventos propios necesita `event_owner`.
- **D7.** "Mis entradas" va en el menú de usuario (`ticketera-ui`) para `customer` y `admin`, tenga o
  no entradas. Sale del header de sales. Un admin sin entradas ve en `/mis-entradas` un mensaje sin
  el link para comprar.

Revisadas con el usuario el 2026-12-03 (grill-me):

- **D1 a D3 se extienden a `event_owner`:** `admin` y `event_owner` nunca tienen `customer`. Asignar o
  aprobar cualquiera de los dos quita `customer`; revocar el último de los dos lo devuelve; asignar
  `customer` a mano a esas cuentas se rechaza. Los `<servicio>:admin` no cuentan. Reemplaza a **D5**:
  `event_owner` deja de ser independiente de `customer`.
- **D7 cambia:** "Mis entradas" va en el menú solo para `customer`. El admin y el owner no la ven.
- **D4 queda sin diseño:** el historial de quien pasa a admin u owner no se resuelve, porque no hay
  datos en producción. Sales conserva la consulta de entradas del admin que ya implementó.
- **Datos:** la semilla deja al admin solo con `admin` y al owner solo con `event_owner`, y una
  migración de identity normaliza las bases existentes.
- Lo implementan `etapa1-identity-roles-excluyentes` y `etapa1-platform-menu-ajustes`.

## Assumptions

Propuestas por defecto, todavía sin confirmar:

- La regla vale solo para el rol de negocio `admin`. Los permisos de servicio (`identity:admin`,
  `payments:admin`, etc.) no excluyen `customer`: son permisos de operación, no tipos de usuario.
- Asignar `customer` a un usuario que tiene `admin` se rechaza (409). Para volver a ser cliente se
  revoca `admin` (D3).
- Datos existentes: una migración de datos de identity quita `customer` a quien hoy tiene los dos
  roles, y el admin inicial pasa a crearse solo con `admin`.
- Los tokens ya emitidos con los dos roles valen hasta que vencen. Duran poco, así que no se invalidan.
- Al pasar a admin, sus reservas pendientes no se pueden pagar (el checkout exige `customer`) y
  vencen solas. Una reserva en proceso de pago termina, porque sales aplica el resultado del pago sin
  mirar el rol, y sus entradas pasan al historial.

## Merge order

```
  1. sales     etapa1-sales-historial-admin          (issue 01, se puede hacer ya)
  2. identity  etapa1-identity-admin-sin-customer    (issue 02)
  3. platform  "Mis entradas" en el menú para admin  (issue 03)
```

El 01 tiene que llegar a `dev` antes que el 02 y el 03, o al mismo tiempo. Si no:

- Con el 02 primero, un admin que había comprado pierde el acceso a su historial.
- Con el 03 primero, el admin ve "Mis entradas" en el menú y `/mis-entradas` le responde 403.

## Out of Scope

- Permisos de catalog (D6).
- Una pantalla de gestión del admin en sales (ver las reservas o ventas de todos).
- La restricción de que un `event_owner` compre entradas de sus propios eventos.
- Quitar "Mis entradas" del header de sales: ya está en el issue 02 de `.scratch/sales-menu-usuario/`.

## Issues

- [`01`](issues/01-sales-historial-admin.md): sales, historial para el admin.
- [`02`](issues/02-identity-invariante-admin-customer.md): identity, la invariante.
- [`03`](issues/03-platform-mis-entradas-admin.md): platform, "Mis entradas" en el menú para admin.

## Comments

- 2026-12-03: estado `done`. Issue 01 hecho (`etapa1-sales-historial-admin`), issue 02 hecho (`etapa1-identity-roles-excluyentes`, que además extiende la regla a `event_owner`) e issue 03 descartado.
