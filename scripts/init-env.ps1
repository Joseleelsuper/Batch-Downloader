$ErrorActionPreference = 'Stop'
$initializer = Join-Path $PSScriptRoot 'init_env.py'
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $initializer
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $initializer
} else {
    & python3 $initializer
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
