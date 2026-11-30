$ErrorActionPreference = 'Stop'

$templates = git -C $PSScriptRoot ls-files -- ':(glob)**/.env.example'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$commit = git -C $PSScriptRoot rev-parse HEAD
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$releaseTags = git -C $PSScriptRoot tag --points-at $commit --list 'v*.*.*'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

foreach ($template in $templates) {
    $source = Join-Path $PSScriptRoot $template
    $envPath = $template -replace '\.example$', ''
    $target = Join-Path $PSScriptRoot $envPath
    if (Test-Path -LiteralPath $target) { continue }

    if ($envPath -ceq '.env' -and $releaseTags) {
        $content = [IO.File]::ReadAllText($source) -creplace '(?m)^GHCR_IMAGE_TAG=[^\r\n]*', "GHCR_IMAGE_TAG=sha-$commit"
        $bytes = [Text.Encoding]::UTF8.GetBytes($content)
        $stream = [IO.File]::Open($target, [IO.FileMode]::CreateNew)
        try {
            $stream.Write($bytes, 0, $bytes.Length)
        } finally {
            $stream.Dispose()
        }
    } else {
        [IO.File]::Copy($source, $target)
    }
    Write-Output "Creado $envPath"
}
