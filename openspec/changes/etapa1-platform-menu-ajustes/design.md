# Design

## Context

El menú de usuario lo arma `ticketera-ui` (`entradas.py`): la tabla `PAGINAS_ADMINISTRACION` define
las entradas de Servicios con su etiqueta, y `entradas_menu` decide las entradas propias ("Mis eventos"
y "Mis entradas") con los roles del token. Lo usan los cinco servicios con interfaz.

Afecta solo a platform (paquete compartido). Sin agregados, eventos, contratos, endpoints ni roles
nuevos.

## Goals / Non-Goals

**Goals:**
- Que todas las etiquetas del menú estén en español.
- Que "Mis entradas" dependa solo de `customer`.

**Non-Goals:**
- Hacer cumplir la exclusión de roles (lo hace identity en `etapa1-identity-roles-excluyentes`).
- Cambiar la URL de inicio por rol (`url_inicio`), que no cambia.

## Decisions

- **"Usuarios"** en lugar de "Identidad": nombra lo que el admin hace en esa página.
- **Regla de "Mis entradas" simplificada:** `CUSTOMER in roles`. Con roles excluyentes, la condición
  sobre `admin` y `event_owner` sobra; quitarla deja una sola fuente de la regla (identity).
- Un `<servicio>:admin` que es cliente sigue viendo "Mis entradas", porque esos roles no excluyen a
  `customer`.

## Risks / Trade-offs

- En una base sin migrar, un admin u owner con `customer` vería "Mis entradas" hasta que identity
  normalice la cuenta. Es transitorio y no habilita compras, porque sales las rechaza igual.

## Despliegue

Sin cambios en `docker-compose.yml`: se reconstruyen las interfaces para tomar la versión nueva del
paquete.
