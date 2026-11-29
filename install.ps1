# herdr.md installer (Windows PowerShell)
# - scripts  -> ~/.herdr-md          (your herdr.md and config.json are never overwritten)
# - mod      -> ~/.config/herdr-app/mods/herdr-md
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$dest = Join-Path $HOME '.herdr-md'
$app = if ($env:HERDR_APP_HOME) { $env:HERDR_APP_HOME } else { Join-Path $HOME '.config\herdr-app' }
$mod = Join-Path $app 'mods\herdr-md'

New-Item -ItemType Directory -Force $dest, $mod | Out-Null
Copy-Item "$here\scripts\sync.py", "$here\scripts\log.py" $dest -Force
foreach ($f in 'herdr.md', 'config.json') {
    if (-not (Test-Path (Join-Path $dest $f))) { Copy-Item "$here\scripts\$f" $dest }
}
# mod.json first: Herdr docks a mod folder it sees without one.
Copy-Item "$here\mods\herdr-md\mod.json" $mod -Force
Copy-Item "$here\mods\herdr-md\doc.svg", "$here\mods\herdr-md\main.js" $mod -Force

$py = 'python3'
try { & python3 -c '' 2>$null; if ($LASTEXITCODE -ne 0) { $py = 'python' } } catch { $py = 'python' }  # Windows ships a non-working python3 stub
& $py (Join-Path $dest 'sync.py')
Write-Host "herdr.md installed. Edit $dest\herdr.md, then open it in Herdr: Ctrl+Shift+P -> `"herdr.md`"."
