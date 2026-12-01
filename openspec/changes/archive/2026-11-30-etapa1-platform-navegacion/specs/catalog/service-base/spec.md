# Spec Delta

## REMOVED Requirements

### Requirement: Página inicial con sesión
**Reason**: La `/` era una página de prueba que mostraba la sesión. Ahora redirige a la entrada única de tiketeAR.
**Migration**: El comportamiento de la `/` lo define `platform/navigation` (Raíz de cada servicio). La sesión de un usuario se sigue pudiendo comprobar con `GET /api/v1/sesion`.
