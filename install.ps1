# herdr.md installer (Windows PowerShell 5.1+ / PowerShell 7)
# - scripts  -> ~/.herdr-md          (your herdr.md and config.json are never overwritten)
# - mod      -> $env:HERDR_APP_HOME or ~/.config/herdr-app, in mods/herdr-md
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$dest = Join-Path $HOME '.herdr-md'
$app = if ($env:HERDR_APP_HOME) { $env:HERDR_APP_HOME } else { Join-Path $HOME '.config\herdr-app' }
$mod = Join-Path $app 'mods\herdr-md'

# A real Python 3 (Windows ships a python3 stub that only opens the Store). The check code is
# never empty: PowerShell 5.1 drops empty arguments.
$check = 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)'
$py = $null
foreach ($c in @(@('python3'), @('python'), @('py', '-3'))) {
    try {
        $rest = @($c | Select-Object -Skip 1)
        & $c[0] @rest -c $check 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $py = $c; break }
    } catch { }
}
if (-not $py) { Write-Error 'herdr.md needs Python 3.8+ (python3, python or py -3).' }

New-Item -ItemType Directory -Force $dest, $mod, (Join-Path $app 'data') | Out-Null
# -LiteralPath everywhere: a path with [ ] must not be read as a wildcard.
foreach ($f in 'common.py', 'sync.py', 'store.py', 'log.py') { Copy-Item -LiteralPath (Join-Path $here "scripts\$f") -Destination $dest -Force }
foreach ($f in 'herdr.md', 'config.json') {
    if (-not (Test-Path -LiteralPath (Join-Path $dest $f))) { Copy-Item -LiteralPath (Join-Path $here "scripts\$f") -Destination $dest }
}
# mod.json first: Herdr docks a mod folder it sees without one.
Copy-Item -LiteralPath (Join-Path $here 'mods\herdr-md\mod.json') -Destination $mod -Force
foreach ($f in 'doc.svg', 'main.js') { Copy-Item -LiteralPath (Join-Path $here "mods\herdr-md\$f") -Destination $mod -Force }

$rest = @($py | Select-Object -Skip 1)
& $py[0] @rest (Join-Path $dest 'sync.py')
if ($LASTEXITCODE -ne 0) { Write-Error 'herdr.md installed, but the first sync reported errors (see above).' }
Write-Host "herdr.md installed: scripts in $dest, mod in $mod (Python: $($py -join ' '))."
Write-Host "Edit $dest\herdr.md, then open it in Herdr from the command palette: `"herdr.md`"."
