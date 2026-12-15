## Diseño

El mapeo del listado a la configuración de venta valida el campo solo en sectores numerados.
La función de generación recibe el tamaño de fila, con 10 como valor por defecto. Mantiene el
namespace y la clave UUID5 `"{sector_id}:{fila}:{numero}"`, por lo que una distribución preexistente
de 10 conserva sus identificadores.

Ambos mecanismos de sincronización reutilizan el mapeo. El conciliador existente se mantiene:
un listado sin cambios no recrea inventario y una configuración inválida no se aplica.

## Orden de integración

Integrar Sales en `dev` antes de publicar layouts variables desde Catalog. No hay migración ni
variables de entorno nuevas en Sales.
