# Changelog de identity

Versionado semántico ([semver.org](https://semver.org/lang/es/)). Generado por el skill `semver` a partir de los commits convencionales que tocaron `services/identity/`.

## [0.3.0] - 2026-12-15

### Funcionalidades

- mini dashboard de estado en /admin/estado (3bbebea)
- estadísticas para el dashboard (a4702a2)
- límite de login configurable (6c685cd)
- recuperación de contraseña y contactos para servicios (8cd85b5)
- checkout del comprador invitado con verificación de email (cf3a0a9)
- toda cuenta conserva un rol de negocio (6d5d8e5)

## [0.2.0] - 2026-12-05

### Funcionalidades

- ids fijos para los usuarios demo (4402967)
- admin y event_owner excluyen el rol customer (11501a5)
- /events como entrada única e inicio por rol (b30bd10)
- solicitudes de roles, baja por el servicio e identity:admin (5622fa9)
- menú de usuario compartido en el header de cada interfaz (59e657b)
- clientes de servicio y tokens con client credentials (ca39d79)

### Correcciones

- correcciones del linter de ruff (8c3b36c)
