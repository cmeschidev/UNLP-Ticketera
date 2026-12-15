#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ArchivoEntorno,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{40}$')][string]$ShaDesplegado,
    [switch]$OrdenInvertido
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Windows PowerShell 5.1 no carga System.Net.Http por defecto (PowerShell 7 lo hace).
Add-Type -AssemblyName System.Net.Http
$PSNativeCommandUseErrorActionPreference = $false
$proyecto = 'ticketera-sim'
$archivo = (Resolve-Path -LiteralPath $ArchivoEntorno).Path
$raiz = Split-Path -Parent $archivo
$compose = (Resolve-Path -LiteralPath (Join-Path $raiz 'docker-compose.yml')).Path
$base = @('--context', 'desktop-linux', 'compose', '-p', $proyecto, '--project-directory', $raiz,
    '-f', $compose, '--env-file', $archivo, '--profile', 'simulador')
$urls = @{
    identity = 'http://127.0.0.1:18001'
    catalog = 'http://127.0.0.1:18002'
    sales = 'http://127.0.0.1:18003'
}
$switches = @{ catalog = 'CATALOG_CACHE_HABILITADA'; sales = 'SALES_CACHE_HABILITADA' }
$datos = @{ catalog = 'listado'; sales = 'disponibilidad' }
$servicios = @('catalog', 'sales')
$corridas = @(
    @{ modo = 'sin-cache'; catalog = $false; sales = $false }
    @{ modo = 'solo-catalog'; catalog = $true; sales = $false }
    @{ modo = 'ambas'; catalog = $true; sales = $true }
)
# Con el orden invertido se separa el efecto del modo del efecto de correr ultimo.
if ($OrdenInvertido) { [Array]::Reverse($corridas) }

function Duracion([TimeSpan]$t) {
    '{0}:{1:00}' -f [Math]::Floor($t.TotalMinutes), $t.Seconds
}

function Aviso([string]$texto) {
    Write-Host "[$([DateTime]::Now.ToString('HH:mm:ss'))] $texto"
}

# Anuncia una etapa, la ejecuta y muestra cuanto tardo. Devuelve lo que devuelva la accion.
function Etapa([string]$titulo, [scriptblock]$accion, [int]$estimadoS = 0) {
    $fin = ''
    if ($estimadoS) {
        $fin = " (aprox. $(Duracion ([TimeSpan]::FromSeconds($estimadoS))), hasta las " +
            "$([DateTime]::Now.AddSeconds($estimadoS).ToString('HH:mm:ss')))"
    }
    Aviso "$titulo...$fin"
    $cronoEtapa = [Diagnostics.Stopwatch]::StartNew()
    $etapaOk = $false
    try {
        & $accion
        $etapaOk = $true
    } finally {
        $resultadoEtapa = if ($etapaOk) { 'listo en' } else { 'INTERRUMPIDO tras' }
        Aviso "$titulo - $resultadoEtapa $(Duracion $cronoEtapa.Elapsed)"
    }
}

function Docker {
    $salida = & docker.exe @args
    if ($LASTEXITCODE -ne 0) { throw 'Fallo Docker; revisar el diagnostico del comando.' }
    $salida
}

function Contenedor([string]$servicio, [switch]$Detenido) {
    $ids = @(Docker @base ps --all --quiet $servicio)
    if ($ids.Count -ne 1) { throw "Se esperaba un unico contenedor de $servicio en $proyecto." }
    $c = @(Docker --context desktop-linux inspect $ids[0] | ConvertFrom-Json)[0]
    $l = $c.Config.Labels
    if ($l.'com.docker.compose.project' -cne $proyecto -or
        $l.'com.docker.compose.service' -cne $servicio -or
        $l.'com.docker.compose.oneoff' -notmatch '^false$' -or
        [IO.Path]::GetFullPath($l.'com.docker.compose.project.config_files') -ne $compose -or
        (-not $Detenido -and -not $c.State.Running)) {
        throw "Identidad o estado ambiguo para $servicio. No continuar."
    }
    $c
}

function ConfigContenedor($c, [string]$nombre) {
    $valores = @($c.Config.Env | Where-Object { $_.StartsWith("$nombre=", [StringComparison]::Ordinal) })
    if ($valores.Count -ne 1) { throw "No se pudo verificar $nombre en el contenedor." }
    $valores[0].Substring($nombre.Length + 1)
}

function PuertoLocal($c, [int]$interno, [int]$externo) {
    $puertos = @($c.NetworkSettings.Ports."$interno/tcp" | Where-Object {
        $_.HostPort -eq "$externo" -and $_.HostIp -in @('127.0.0.1', '0.0.0.0')
    })
    if ($puertos.Count -ne 1) { throw "El puerto local $externo no pertenece al contenedor esperado." }
}

function Api([string]$servicio, [string]$ruta, [string]$token, [string]$json) {
    $metodo = if ($json) { [Net.Http.HttpMethod]::Post } else { [Net.Http.HttpMethod]::Get }
    $req = [Net.Http.HttpRequestMessage]::new($metodo, ($urls[$servicio] + $ruta))
    $respuesta = $null
    try {
        if ($token) { $req.Headers.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $token) }
        if ($json) { $req.Content = [Net.Http.StringContent]::new($json, [Text.Encoding]::UTF8, 'application/json') }
        $respuesta = $http.SendAsync($req).GetAwaiter().GetResult()
        if (-not $respuesta.IsSuccessStatusCode) { throw "HTTP $([int]$respuesta.StatusCode)" }
        ConvertFrom-Json -InputObject ($respuesta.Content.ReadAsStringAsync().GetAwaiter().GetResult())
    } catch {
        # No propagar mensajes/cuerpos de HTTP ni headers de autenticacion.
        $estado = if ($null -ne $respuesta) { "HTTP $([int]$respuesta.StatusCode)" } else { 'sin respuesta' }
        throw "$servicio $ruta`: $estado o JSON invalido."
    } finally {
        if ($null -ne $respuesta) { $respuesta.Dispose() }
        $req.Dispose()
    }
}

function Token {
    $login = @{
        email = $admin.UserName
        password = $admin.GetNetworkCredential().Password
    } | ConvertTo-Json -Compress
    $respuesta = Api identity '/api/v1/auth/login' -json $login
    if ($respuesta.access_token -isnot [string] -or -not $respuesta.access_token) {
        throw 'Identity no devolvio un token utilizable.'
    }
    $respuesta.access_token
}

function Guardar($valor, [string]$ruta) {
    ConvertTo-Json -InputObject $valor -Depth 10 | Set-Content -LiteralPath $ruta -Encoding UTF8
}

function Contador($valor, [switch]$Nulo) {
    if ($Nulo -and $null -eq $valor) { return $null }
    if (($valor -isnot [int] -and $valor -isnot [long]) -or $valor -lt 0) {
        throw 'La API devolvio un contador invalido.'
    }
    $valor
}

function Snapshot([string]$ruta, $modo, [string]$token) {
    $todos = @{}
    foreach ($s in $servicios) {
        $r = Api $s '/api/v1/cache/estadisticas' -token $token
        if ($r.servicio -cne $s -or $r.habilitada -isnot [bool] -or $r.habilitada -ne $modo[$s]) {
            throw "Estado de cache inesperado en $s. Verificar el despliegue de Q2 y los interruptores."
        }
        $d = $r.datos.($datos[$s])
        $todos[$s] = @{
            servicio = $s; habilitada = $r.habilitada; errores = (Contador $r.errores)
            datos = @{ ($datos[$s]) = @{
                aciertos = (Contador $d.aciertos -Nulo); fallos = (Contador $d.fallos -Nulo)
            } }
        }
    }
    Guardar $todos $ruta
}

function Pagina {
    Api catalog '/api/v1/events?page=1&size=3'
}

function Disponibilidad($pagina) {
    foreach ($item in $pagina.items) {
        if (-not $item.id) { throw 'Catalog devolvio un evento sin identificador.' }
        $id = [Uri]::EscapeDataString($item.id)
        $null = Api sales "/api/v1/events/$id/availability"
    }
}

function Recrear($valores) {
    foreach ($s in $servicios) {
        [Environment]::SetEnvironmentVariable($switches[$s], $valores[$s], 'Process')
    }
    Docker @base up --detach --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 120 @servicios
    foreach ($s in $servicios) {
        $nuevo = Contenedor $s
        if ($nuevo.Image -ne $original[$s].Image -or (ConfigContenedor $nuevo $switches[$s]) -cne $valores[$s]) {
            throw "No se pudo verificar la imagen o configuracion de $s."
        }
        if ($s -eq 'catalog') { PuertoLocal $nuevo 8002 18002 } else { PuertoLocal $nuevo 8003 18003 }
    }
}

function Locust([string]$id, [string]$tiempo) {
    $log = Join-Path $salida "$id.log"
    # Un visitante anonimo; nunca se pasa el token de snapshots al contenedor.
    $ErrorActionPreference = 'Continue' # PowerShell 5.1 envuelve stderr nativo como errores.
    & docker.exe @base run --rm --no-deps --pull never -T `
        -e "SIM_CORRIDA=$id" -e LOCUST_HEADLESS=true -e LOCUST_USERS=100 -e LOCUST_SPAWN_RATE=10 `
        -e "LOCUST_RUN_TIME=$tiempo" -e LOCUST_STOP_TIMEOUT=30 `
        -e SIM_PESO_VISITANTE=9 -e SIM_PESO_CLIENTE=0 -e SIM_BUSQUEDAS_SIN_RESULTADO=0.1 `
        -e SIM_TIMEOUT_S=10 simulador *> $log
    $codigo = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    foreach ($sufijo in '_stats.csv', '_stats_history.csv', '_failures.csv', '_exceptions.csv', '.html') {
        $resultado = Join-Path $resultados "$id$sufijo"
        if (-not (Test-Path -LiteralPath $resultado -PathType Leaf)) {
            throw "Locust no genero $id$sufijo (salida $codigo). Revisar $log."
        }
        Move-Item -LiteralPath $resultado -Destination $salida
    }
    if ($codigo -notin @(0, 1)) { throw "Locust termino con salida inesperada $codigo. Revisar $log." }
    $agregado = @(Import-Csv -LiteralPath (Join-Path $salida "${id}_stats.csv") | Where-Object {
        $_.Name -ceq 'Aggregated' -and -not $_.Type
    })
    if ($agregado.Count -ne 1 -or [long]$agregado[0].'Request Count' -le 0) {
        throw "Locust no registro requests en $id. Revisar $log."
    }
    $codigo
}

$mutex = [Threading.Mutex]::new($false, 'Local\ticketera-sim-comparacion-cache')
$bloqueado = $false
$http = $null
$restaurar = $false
$manifiesto = $null
$cronoTotal = [Diagnostics.Stopwatch]::StartNew()
try {
    Aviso 'Preparacion: verificando proyecto, imagenes y configuracion...'
    try { $bloqueado = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $bloqueado = $true }
    if (-not $bloqueado) { throw 'Ya hay una comparacion en curso.' }
    $contexto = @(Docker context inspect desktop-linux | ConvertFrom-Json)[0]
    if ($contexto.Endpoints.docker.Host -cne 'npipe:////./pipe/dockerDesktopLinuxEngine') {
        throw 'El contexto desktop-linux no apunta al motor local esperado.'
    }
    $config = Docker @base config --format json | ConvertFrom-Json
    if ($config.name -cne $proyecto -or $config.services.simulador.environment.SIM_ENTORNO -cne 'simulador') {
        throw 'El archivo no configura el entorno aislado del simulador.'
    }
    if (@(Docker @base ps --quiet simulador).Count) { throw 'Ya hay un simulador activo en el proyecto.' }
    $original = @{}
    foreach ($s in @('redis', 'identity') + $servicios) { $original[$s] = Contenedor $s }
    PuertoLocal $original.identity 8001 18001
    PuertoLocal $original.catalog 8002 18002
    PuertoLocal $original.sales 8003 18003
    $red = @(Docker --context desktop-linux network inspect "${proyecto}_default" | ConvertFrom-Json)[0]
    if ($red.Labels.'com.docker.compose.project' -cne $proyecto -or
        $red.Labels.'com.docker.compose.network' -cne 'default') { throw 'La red no pertenece al proyecto aislado.' }
    foreach ($s in $original.Keys) {
        $redDelServicio = $original[$s].NetworkSettings.Networks."${proyecto}_default"
        if ($redDelServicio.NetworkID -ne $red.Id) { throw "$s no usa la red aislada." }
    }
    $destinosRedis = @(
        foreach ($equipo in $red.Containers.PSObject.Properties.Name) {
            $vecino = @(Docker --context desktop-linux inspect $equipo | ConvertFrom-Json)[0]
            if ('redis' -cin $vecino.NetworkSettings.Networks."${proyecto}_default".Aliases) { $vecino.Id }
        }
    )
    if ($destinosRedis.Count -ne 1 -or $destinosRedis[0] -cne $original.redis.Id) {
        throw 'El alias redis no identifica inequivocamente el contenedor del proyecto.'
    }

    $inicial = @{}
    $shell = @{}
    $imagenes = @{}
    foreach ($s in $servicios) {
        $nombre = $switches[$s]
        $inicial[$s] = ConfigContenedor $original[$s] $nombre
        $shell[$s] = [Environment]::GetEnvironmentVariable($nombre, 'Process')
        $imagenes[$s] = $original[$s].Image
        $ref = if ($config.services.$s.PSObject.Properties['image']) { $config.services.$s.image } else { "$proyecto-$s" }
        if ((Docker --context desktop-linux image inspect --format '{{.Id}}' $ref) -cne $imagenes[$s]) {
            throw "La imagen local de $s no coincide con la imagen activa."
        }
        foreach ($variable in $config.services.$s.environment.PSObject.Properties) {
            if ($variable.Name -cne $nombre -and
                (ConfigContenedor $original[$s] $variable.Name) -cne [string]$variable.Value) {
                throw "La configuracion de $s no coincide con el entorno activo: $($variable.Name)."
            }
        }
        if ((ConfigContenedor $original[$s] 'REDIS_URL') -cne 'redis://redis:6379/0') {
            throw "$s no apunta al Redis del entorno aislado."
        }
    }
    $refSim = if ($config.services.simulador.PSObject.Properties['image']) { $config.services.simulador.image } else {
        "$proyecto-simulador"
    }
    $imagenes.simulador = Docker --context desktop-linux image inspect --format '{{.Id}}' $refSim
    $montaje = @($config.services.simulador.volumes | Where-Object { $_.type -eq 'bind' -and $_.target -eq '/resultados' })
    $resultados = Join-Path $raiz 'resultados-simulador'
    if ($montaje.Count -ne 1 -or [IO.Path]::GetFullPath($montaje[0].source) -ne $resultados) {
        throw 'El montaje de resultados del simulador no es el esperado.'
    }

    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $handler.UseCookies = $false
    $handler.AllowAutoRedirect = $false
    $http = [Net.Http.HttpClient]::new($handler)
    $http.Timeout = [TimeSpan]::FromSeconds(10)
    $admin = Get-Credential -Message "Cuenta admin de $proyecto (solo para las estadisticas)"
    if ($null -eq $admin) { throw 'No se ingresaron credenciales.' }

    $cronoTotal.Restart() # No contar la espera de las credenciales.
    $lote = [Guid]::NewGuid().ToString('N').Substring(0, 8)
    $salida = Join-Path $resultados "cache-$lote"
    New-Item -ItemType Directory -Path $salida | Out-Null
    $rutaManifiesto = Join-Path $salida 'manifiesto.json'
    $pagina = Pagina
    $total = Contador $pagina.total
    if ($total -lt 1 -or @($pagina.items).Count -lt 1) { throw 'No hay eventos publicados para comparar.' }
    Disponibilidad $pagina
    $manifiesto = [ordered]@{
        sha_desplegado = $ShaDesplegado; proyecto = $proyecto; publicados = $total
        inicio_utc = [DateTime]::UtcNow.ToString('o'); imagenes = $imagenes; configuracion_original = $inicial
        carga = @{
            usuarios = 100; rampa_por_segundo = 10; warmup = '30s'; medida = '3m'; espera_ttl_s = 65
            peso_visitante = 9; peso_cliente = 0; busquedas_sin_resultado = 0.1; timeout_s = 10; stop_timeout_s = 30
            umbral_p95_ms = $config.services.simulador.environment.SIM_P95_MS
            umbral_errores = $config.services.simulador.environment.SIM_MAX_ERRORES
        }
        orden = @($corridas | ForEach-Object { $_.modo })
        corridas = @(); estado = 'incompleto'; restaurada = $false
    }
    Guardar $manifiesto $rutaManifiesto
    $estadoOriginal = @{}
    foreach ($s in $servicios) {
        if ($inicial[$s] -cnotin @('true', 'false')) { throw "Interruptor original de $s no canonico." }
        $estadoOriginal[$s] = $inicial[$s] -ceq 'true'
    }
    # Comprobar Q2 antes de detener nada: ambos endpoints y el contrato de estadisticas.
    Aviso "Lote ${lote}: $total eventos publicados, $($corridas.Count) modos. Resultados en $salida"
    Aviso "Orden: $($manifiesto.orden -join ', ')"
    Etapa 'Preflight: estadisticas de cache' {
        Snapshot (Join-Path $salida 'preflight.json') $estadoOriginal (Token)
    }
    $n = 0
    foreach ($modo in $corridas) {
        if ((Contenedor 'redis').Id -cne $original.redis.Id -or (Contenedor 'identity').Id -cne $original.identity.Id) {
            throw 'Redis o Identity cambio durante la comparacion.'
        }
        $cronoModo = [Diagnostics.Stopwatch]::StartNew()
        $prefijo = "[modo $($n + 1)/$($corridas.Count) $($modo.modo)]"
        Write-Host ''
        Aviso "$prefijo comienza: cache catalog=$($modo.catalog), sales=$($modo.sales)"
        $restaurar = $true
        Etapa "$prefijo 1/5 detener catalog y sales" { Docker @base stop @servicios }
        # Redis tambien contiene locks y otros datos: no se borra ninguna clave.
        Etapa "$prefijo 2/5 esperar que venzan las copias en Redis" { Start-Sleep -Seconds 65 } 65
        Etapa "$prefijo 3/5 recrear catalog y sales" {
            Recrear @{ catalog = "$($modo.catalog)".ToLowerInvariant(); sales = "$($modo.sales)".ToLowerInvariant() }
        }
        $n++
        $id = "$lote-c$n"
        $pagina = Pagina
        if ($pagina.total -ne $total) { throw 'Cambio el total publicado antes de la corrida.' }
        Disponibilidad $pagina
        $token = Token
        Snapshot (Join-Path $salida "$id-inicial.json") $modo $token
        $warm = Etapa "$prefijo 4/5 calentamiento con Locust" { Locust "$id-w" '30s' } 35
        $procesos = @{}
        foreach ($s in @('redis') + $servicios) {
            $c = Contenedor $s
            $procesos[$s] = "$($c.Id)/$($c.State.StartedAt)/$($c.RestartCount)"
        }
        Snapshot (Join-Path $salida "$id-warmup.json") $modo $token
        $codigo = Etapa "$prefijo 5/5 medicion con Locust" { Locust $id '3m' } 185
        Snapshot (Join-Path $salida "$id-final.json") $modo $token
        foreach ($s in $procesos.Keys) {
            $c = Contenedor $s
            if ($procesos[$s] -cne "$($c.Id)/$($c.State.StartedAt)/$($c.RestartCount)") {
                throw "$s reinicio durante la medicion: deltas no comparables."
            }
        }
        $token = $null
        if ((Pagina).total -ne $total) { throw 'Cambio el total publicado durante la corrida.' }
        $manifiesto.corridas += @{
            id = $id; modo = $modo.modo; catalog = $modo.catalog; sales = $modo.sales
            salida_warmup = $warm; salida_locust = $codigo; publicados = $total
        }
        Guardar $manifiesto $rutaManifiesto
        Aviso "$prefijo terminado en $(Duracion $cronoModo.Elapsed) (total: $(Duracion $cronoTotal.Elapsed))"
    }
    $manifiesto.estado = 'medido'
    Write-Host ''
} finally {
    try {
        if ($restaurar) {
            try {
                Etapa 'Restaurar la configuracion original de catalog y sales' { Recrear $inicial }
                $manifiesto.restaurada = $true
            } finally {
                foreach ($s in $servicios) {
                    [Environment]::SetEnvironmentVariable($switches[$s], $shell[$s], 'Process')
                }
                Guardar $manifiesto $rutaManifiesto
            }
        }
    } finally {
        if ($null -ne $http) { $http.Dispose() }
        if ($bloqueado) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}
Aviso 'Generando el resumen...'
& python (Join-Path $PSScriptRoot 'resumir.py') $rutaManifiesto
if ($LASTEXITCODE -ne 0) { throw "No se pudo generar el resumen. Artefactos en $salida." }
Aviso "Comparacion terminada en $(Duracion $cronoTotal.Elapsed). Resultados en $salida"
