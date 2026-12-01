$ErrorActionPreference = 'Stop'
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$frontendRoot = Join-Path $repositoryRoot 'frontend'
$nodeCommand = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCommand) {
    $nodeExe = $nodeCommand.Source
} else {
    $nodeExe = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe'
}
if (-not (Test-Path -LiteralPath $nodeExe)) { throw 'Install Node.js before starting the frontend' }
if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot '.env.local'))) {
    throw 'Run deploy.ps1 first to configure the AWS API endpoint'
}
Push-Location $frontendRoot
try {
    & $nodeExe 'node_modules/vite/bin/vite.js' --host 127.0.0.1 --port 5173 --strictPort
} finally {
    Pop-Location
}
