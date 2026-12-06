param([Parameter(Mandatory=$true)][string]$Frontend)
$ErrorActionPreference = 'Stop'
# Junctions support Windows Flutter plugins without changing Developer Mode.
$metadata = Get-Content -LiteralPath (Join-Path $Frontend '.flutter-plugins-dependencies') -Raw | ConvertFrom-Json
$linkRoot = Join-Path $Frontend 'windows\flutter\ephemeral\.plugin_symlinks'
New-Item -ItemType Directory -Path $linkRoot -Force | Out-Null
foreach ($plugin in $metadata.plugins.windows) {
    $target = [IO.Path]::GetFullPath($plugin.path)
    if (-not (Test-Path -LiteralPath $target -PathType Container)) { throw "Missing plugin: $($plugin.name)" }
    if ($plugin.name -notmatch '^[a-zA-Z0-9_]+$') { throw 'Invalid plugin name.' }
    $link = Join-Path $linkRoot $plugin.name
    if (-not (Test-Path -LiteralPath $link)) {
        New-Item -ItemType Junction -Path $link -Target $target | Out-Null
    }
}
