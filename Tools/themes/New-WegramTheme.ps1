[CmdletBinding()]
param(
    [Parameter(Mandatory, Position=0)][string]$Recipe,
    [string]$Python,
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
if (-not $Python) {
    $runtime = Join-Path $HOME '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
    if (Test-Path -LiteralPath $runtime -PathType Leaf) {
        $Python = $runtime
    } else {
        $Python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    }
}
$params = @('-B', (Join-Path $PSScriptRoot 'create_theme.py'), (Resolve-Path -LiteralPath $Recipe).Path)
if ($Apply) { $params += '--apply' }
& $Python @params
if ($LASTEXITCODE -ne 0) { throw 'Theme validation or installation failed.' }
