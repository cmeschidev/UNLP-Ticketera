# Tasks

## 1. platform: ticketera-ui

- [x] 1.1 La entrada "Identity" de `PAGINAS_ADMINISTRACION` pasa a "Usuarios"; tests de `test_entradas.py` actualizados
- [x] 1.2 `entradas_menu` muestra "Mis entradas" si el usuario tiene `customer`, sin mirar `admin` ni `event_owner`; tests del menú por rol

## 2. Documentación

- [x] 2.1 Actualizar el mockup `docs/mockups/platform/menu-usuario.svg`, el README de `ticketera-ui`, el README raíz y `docs/bitacora.md`

## 3. Verificación

- [x] 3.1 ruff, `openspec validate --strict` y tests de `ticketera-ui`
- [x] 3.2 Desde una copia limpia y solo con Docker, `docker compose up --build`; en el navegador, el admin ve "Usuarios" en Servicios y no ve "Mis entradas", y el cliente ve "Mis entradas"
