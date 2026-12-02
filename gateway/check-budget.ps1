param([switch]$EarlySlice)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

$project = 'nusa-gateway-t08-' + [guid]::NewGuid().ToString('N')
$scratch = Join-Path $PSScriptRoot ('.t08-' + [guid]::NewGuid())
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$env:BUDGET_FIXTURE_CONFIG = if ($EarlySlice) { 'budget-strict.yaml' } else { 'budget-stop.yaml' }
$env:GATEWAY_SLICE_PATH = $PSScriptRoot
$env:GATEWAY_CONTRACTS_PATH = Join-Path $scratch 'contracts'
$compose = @(
    'compose', '-p', $project,
    '-f', (Join-Path $scratch 'docker/fixtures/budget-compose.yaml'),
    '-f', (Join-Path $PSScriptRoot 'budget-compose.yaml')
)

New-Item -ItemType Directory -Path $scratch | Out-Null
try {
    git -C (Split-Path -Parent $PSScriptRoot) archive --format=zip --output="$scratch/t02.zip" b2aea5c docker/fixtures
    if ($LASTEXITCODE) { throw 'Unable to export the pinned T02 fixture' }
    git -C (Split-Path -Parent $PSScriptRoot) archive --format=zip --output="$scratch/t03.zip" 0d11e3b contracts
    if ($LASTEXITCODE) { throw 'Unable to export the pinned T03 contracts' }
    Expand-Archive -LiteralPath "$scratch/t02.zip" -DestinationPath $scratch
    Expand-Archive -LiteralPath "$scratch/t03.zip" -DestinationPath $scratch
    $fixture = Join-Path $scratch "docker/fixtures"
    $strict = [IO.File]::ReadAllText((Join-Path $fixture "budget-strict.yaml"))
    [IO.File]::WriteAllText((Join-Path $fixture "budget-stop.yaml"), $strict + "`n" + [IO.File]::ReadAllText((Join-Path $PSScriptRoot "proxy-cap.yaml")))

    try {
        docker @compose up -d --pull never --no-build --wait --wait-timeout 150
        if ($LASTEXITCODE) { throw 'T02 fixture startup failed' }
        $probe = 'gateway.budget_stop_probe'
        if ($EarlySlice) {
            docker @compose exec -T proxy python -u /fixtures/budget_probe.py strict
            if ($LASTEXITCODE) { throw 'Pinned T02 proof failed' }
            $probe = 'gateway.budget_probe'
        }
        docker @compose exec -T -e PYTHONPATH=/:/fixtures -e PYTHONDONTWRITEBYTECODE=1 proxy python -u -m $probe
        if ($LASTEXITCODE) { throw 'Gateway budget probe failed' }
    } finally {
        docker @compose down --volumes
        if ($LASTEXITCODE) { throw 'T08 Compose cleanup failed' }
    }
} finally {
    $resolved = (Resolve-Path -LiteralPath $scratch).Path
    $parent = (Resolve-Path -LiteralPath $PSScriptRoot).Path
    if ((Split-Path -Parent $resolved) -ne $parent) {
        throw "Unexpected fixture path: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
