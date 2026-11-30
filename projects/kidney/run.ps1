param(
    [ValidateSet('rules', 'ollama', 'deepseek')]
    [string]$Provider = 'ollama',
    [int]$Port = 8765,
    [switch]$Legacy
)

$useLegacy = $Legacy -or $PSBoundParameters.ContainsKey('Provider')

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $projectRoot '.venv/Scripts/python.exe'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    python -m venv (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$packages = @('mas-sim', 'kidney-app', 'mcp')
$project = $PSScriptRoot
if (-not $useLegacy) {
    $packages += 'nicegui'
    $project = "${PSScriptRoot}[ui]"
}

& $python -m pip show @packages | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install -e $projectRoot -e $project
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not $useLegacy) {
    & $python -X utf8 -m kidney_app.chat_ui --port $Port
    exit $LASTEXITCODE
}

$serverArgs = @(
    '-X', 'utf8', '-m', 'kidney_app', 'serve', '--provider', $Provider, '--port', $Port,
    '--model', (Join-Path $PSScriptRoot 'models/demo'), '--output', (Join-Path $PSScriptRoot 'runs')
)
& $python @serverArgs
exit $LASTEXITCODE
