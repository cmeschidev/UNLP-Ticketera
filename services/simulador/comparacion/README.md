# Comparación de cachés — Etapa II

Para Claudio: usar el proyecto **`ticketera-sim` ya desplegado**, con el dataset de 1.500 eventos
ya cargado. El script registra el `total` realmente publicado: puede ser menor que el total del
dataset. No crea eventos, no los publica ni ejecuta el cargador. Si cambia el total durante la
comparación, se aborta; mantener el entorno sin publicaciones, compras ni otras corridas.

## Antes de ejecutar

- **Q2** es un prerrequisito: las imágenes desplegadas deben aceptar ambos interruptores y
  exponer `GET /api/v1/cache/estadisticas` con el contrato común, incluidos `listado` y
  `disponibilidad`. **Q3 no es una dependencia directa** del escenario. La carga usa el listado
  público y la disponibilidad de Sales; no usa Recommendations ni escribe eventos.
- Usar Docker Desktop en Windows, contexto local `desktop-linux`, PowerShell 5.1 o superior y
  Python 3.11+. Tener preparadas las imágenes de Catalog, Sales y Simulador del mismo SHA, con
  los tags del proyecto sin cambios. El script no construye ni descarga imágenes.
- Usar el `simulador.env` de la raíz **que levantó el entorno**, junto a su `docker-compose.yml`;
  puede ser otra raíz que la del script. Deben estar arriba `identity`, `catalog`, `sales` y
  `redis`. Confirmar que Sales ya sincronizó el dataset. Se verifican los puertos locales
  `18001`, `18002`, `18003` y la pertenencia al proyecto antes de usar las APIs.
- Confirmar que nadie está usando ese entorno. Usar una cuenta admin **de ese proyecto** para
  tomar snapshots; las credenciales se piden de forma interactiva. No pasar un token ni una
  contraseña por consola, archivo `.env` o argumento.

Desde el worktree con estos scripts:

```powershell
.\services\simulador\comparacion\cache.ps1 `
  -ArchivoEntorno C:\ruta\del\despliegue\simulador.env `
  -ShaDesplegado <SHA-completo-de-las-imagenes>
```

Con `-OrdenInvertido` los modos corren al revés: `ambas`, `solo-catalog`, `sin-cache`. Sirve para
ver si una diferencia acompaña al modo o a la posición en la que corrió. El manifiesto y el resumen
registran el orden de ejecución; las tablas mantienen siempre el orden de abajo.

## Qué se ejecuta

| Orden | Modo | Catalog | Sales |
|---|---|---|---|
| 1 | `sin-cache` | apagada | apagada |
| 2 | `solo-catalog` | encendida | apagada |
| 3 | `ambas` | encendida | encendida |

El script comprueba el contexto, proyecto, etiquetas, red y contenedor de Redis. Si no coinciden,
aborta. **No ejecuta `FLUSHDB` ni borra ninguna clave.** Redis comparte la base lógica con datos
ajenos a las cachés; incluso con un Redis aislado eso no sería seguro. Para cada modo, detiene
solo Catalog y Sales por 65 s (TTL de 60 y 5 s), luego los recrea con las mismas imágenes
y con los interruptores del modo. No reinicia Redis ni modifica volúmenes ni archivos de entorno.

Se usa `Visitante` (peso 9; clientes nuevos desactivados), con los pesos originales de portada,
página siguiente, búsqueda y detalle. En todas las corridas: **100 usuarios, 10/s de rampa,
30 s de warmup, 3 min de medición**, 10 % de búsquedas sin coincidencia y timeout HTTP de 10 s.
Locust tiene hasta 30 s para terminar tareas en curso. Se conservan los umbrales del entorno.
El código 1 de Locust queda registrado y no corta la secuencia si se generaron los artefactos;
una corrida sin requests no se resume como válida. El generador es de lazo cerrado: se
mantienen concurrencia y mezcla esperada, no RPS ni secuencia exacta de requests.

Después de cada warmup se toma el snapshot base y después de medir, el final, vía HTTP con
credenciales que permanecen en memoria y no se pasan a Locust. El `finally` recrea Catalog y
Sales con sus interruptores originales y restaura las variables del proceso, aun si falla una
corrida. Verificar `restaurada: true` en el manifiesto. Si Docker queda inaccesible o se cierra
la consola a la fuerza, la restauración automática no se puede garantizar: usar los valores de
`configuracion_original` para recrear solo esos servicios en **el mismo proyecto aislado**.

## Artefactos y lectura

En `resultados-simulador/cache-<lote>/` (raíz del despliegue) quedan CSV, HTML y logs de Locust
por fase, snapshots JSON, `manifiesto.json`, `resumen.csv` y `resumen.md`. Los resultados no se
versionan. Para regenerar el resumen sin levantar servicios:

```powershell
python .\services\simulador\comparacion\resumir.py C:\ruta\al\lote\manifiesto.json
```

- Usar solo los artefactos medidos para comparar requests, RPS, errores, latencia media,
  p50/p90/p95/p99 y extremos, por operación y agregado. Revisar el historial de Locust para
  distinguir la rampa de tramos estables y descartar saturación del generador.
- Estadísticas de caché: **snapshot final menos snapshot posterior al warmup**. La tasa es
  `Δaciertos / (Δaciertos + Δfallos)`. Contadores no disponibles y tasas sin denominador no son
  ceros. El polling y otras lecturas internas pueden contribuir al delta; las estadísticas
  no atribuyen cada hit a Locust. Un reinicio en la ventana invalida los deltas.
- Comparar 2 vs. 1 para `catalog portada`, `catalog página siguiente` y `catalog búsqueda`;
  3 vs. 2 para `sales detalle`; y 3 vs. 1 para el efecto combinado. La tarea de detalle
  también consulta portada, por lo que no conviene atribuir efectos solo con el agregado.
- Registrar el total, SHA, hardware y demás actividad de la máquina. Una corrida por modo da
  una comparación local descriptiva, no capacidad de producción ni un intervalo de confianza.
