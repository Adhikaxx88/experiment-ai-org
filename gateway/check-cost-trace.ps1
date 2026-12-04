param([switch]$Transport)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

$project = 'nusa-gateway-t09-' + [guid]::NewGuid().ToString('N')
$scratch = Join-Path $PSScriptRoot ('.t09-' + [guid]::NewGuid())
$env:GATEWAY_DISTINCT_IDS = if ($Transport) { '1' } else { '0' }
$env:BUDGET_FIXTURE_CONFIG = 'budget-strict.yaml'
$env:GATEWAY_SLICE_PATH = $PSScriptRoot
$env:GATEWAY_CONTRACTS_PATH = Join-Path $scratch 'contracts'
$repo = Split-Path -Parent $PSScriptRoot
$compose = @(
    'compose', '-p', $project, '--env-file', (Join-Path $scratch 'compose.env'),
    '-f', (Join-Path $scratch 'docker/fixtures/budget-compose.yaml'),
    '-f', (Join-Path $PSScriptRoot 'cost-trace-compose.yaml')
)

New-Item -ItemType Directory -Path $scratch | Out-Null
try {
    [IO.File]::WriteAllText((Join-Path $scratch 'compose.env'), '')
    git -C $repo archive --format=zip --output="$scratch/t02.zip" b2aea5c docker/fixtures
    if ($LASTEXITCODE) { throw 'Unable to export the pinned T02 fixture' }
    git -C $repo archive --format=zip --output="$scratch/t03.zip" 0d11e3b contracts
    if ($LASTEXITCODE) { throw 'Unable to export the pinned T03 contracts' }
    Expand-Archive -LiteralPath "$scratch/t02.zip" -DestinationPath $scratch
    Expand-Archive -LiteralPath "$scratch/t03.zip" -DestinationPath $scratch

    try {
        docker @compose up -d --pull never --no-build --wait --wait-timeout 150
        if ($LASTEXITCODE) { throw 'T09 fixture startup failed' }
        $probe = if ($Transport) { 'gateway.run_transport_probe' } else { 'gateway.cost_trace_probe' }
        docker @compose exec -T trace python -u -m $probe
        if ($LASTEXITCODE) { throw 'Gateway cost and trace probe failed' }
    } finally {
        docker @compose down --volumes
        if ($LASTEXITCODE) { throw 'T09 Compose cleanup failed' }
    }
} finally {
    $resolved = (Resolve-Path -LiteralPath $scratch).Path
    $parent = (Resolve-Path -LiteralPath $PSScriptRoot).Path
    if ((Split-Path -Parent $resolved) -ne $parent) {
        throw "Unexpected fixture path: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
