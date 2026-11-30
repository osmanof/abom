param(
    [ValidateSet('rules', 'ollama', 'deepseek')]
    [string]$Provider = 'ollama',
    [int]$Port = 8765
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $projectRoot '.venv/Scripts/python.exe'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    python -m venv (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& $python -m pip show mas-sim kidney-app mcp | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install -e $projectRoot -e $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$serverArgs = @(
    '-X', 'utf8', '-m', 'kidney_app', 'serve', '--provider', $Provider, '--port', $Port,
    '--model', (Join-Path $PSScriptRoot 'models/demo'), '--output', (Join-Path $PSScriptRoot 'runs')
)
& $python @serverArgs
exit $LASTEXITCODE
