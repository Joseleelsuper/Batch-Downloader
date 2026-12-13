$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$templates = git -C $repositoryRoot ls-files -- ':(glob)**/.env.example'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$commit = git -C $repositoryRoot rev-parse HEAD
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$releaseTags = git -C $repositoryRoot tag --points-at $commit --list 'v*.*.*'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

foreach ($template in $templates) {
    $source = Join-Path $repositoryRoot $template
    $envPath = $template -replace '\.example$', ''
    $target = Join-Path $repositoryRoot $envPath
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
