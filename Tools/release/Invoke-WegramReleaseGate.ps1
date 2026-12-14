#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('local', 'preflight', 'public-github', 'public-all')][string] $Stage,
    [Parameter(Mandatory)][string] $Bundle,
    [string] $SourceRoot = (Join-Path $PSScriptRoot '../..'),
    [string] $Python = 'python',
    [string] $Git = 'git',
    [string] $BuildTools,
    [string] $Java,
    [string] $AbiRuntime,
    [string] $PublicConfig = (Join-Path $PSScriptRoot 'public-config.json'),
    [string] $ResultPath
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$bundlePath = (Resolve-Path -LiteralPath $Bundle).Path
$manifest = Join-Path $bundlePath 'release-manifest.json'
if (!$BuildTools) {
    $sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { $env:ANDROID_SDK_ROOT }
    if (!$sdk) { throw 'Set ANDROID_HOME or provide -BuildTools.' }
    $BuildTools = Join-Path $sdk 'build-tools/36.0.0'
}
if (!$Java -and $env:JAVA_HOME) { $Java = Join-Path $env:JAVA_HOME 'bin/java' }
if (!$ResultPath) { $ResultPath = Join-Path $bundlePath "$Stage-verification.json" }

$mode = if ($Stage.StartsWith('public-')) { 'public' } else { $Stage }
$arguments = @('-B', (Join-Path $PSScriptRoot 'verify_release.py'), $mode,
    '--manifest', $manifest, '--build-tools', $BuildTools, '--git', $Git,
    '--public-config', $PublicConfig, '--json-out', $ResultPath)
if ($Java) { $arguments += @('--java', $Java) }
if ($mode -eq 'public') {
    $arguments += @('--public-phase', $Stage.Substring('public-'.Length))
} else {
    $data = Get-Content -Raw -LiteralPath $manifest | ConvertFrom-Json
    $name = $data.apkFileName
    if ($name -cnotmatch '^Wegram-[0-9]+(?:\.[0-9]+)+-[0-9]+-arm64(?:-diagnostics|-developer)?\.apk$') {
        throw 'Release manifest does not contain a Wegram APK basename.'
    }
    $arguments += @('--repo', $SourceRoot, '--apk', (Join-Path $bundlePath $name),
        '--evidence', (Join-Path $bundlePath 'build-evidence.json'))
    if (!$AbiRuntime -and (Test-Path -LiteralPath (Join-Path $bundlePath 'abi-runtime.json'))) {
        $AbiRuntime = Join-Path $bundlePath 'abi-runtime.json'
    }
    if ($AbiRuntime -and $data.architectureRuntimeSha256) { $arguments += @('--abi-runtime', $AbiRuntime) }
}

& $Python @arguments
exit $LASTEXITCODE
