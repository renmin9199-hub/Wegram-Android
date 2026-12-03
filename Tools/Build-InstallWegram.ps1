[CmdletBinding()]
param(
    [string] $SourceRoot = (Join-Path $PSScriptRoot '..'),
    [Parameter(Mandatory)][string] $JavaHome,
    [Parameter(Mandatory)][string] $AndroidSdk,
    [Parameter(Mandatory)][string] $SigningProperties,
    [Parameter(Mandatory)][string] $TrustedApk,
    [string] $GradleUserHome,
    [string] $OutputDirectory,
    [ValidateRange(1, 16)][int] $Workers = 3,
    [ValidateRange(3, 16)][int] $HeapGiB = 5,
    [ValidateRange(0, 199999999)][int] $BuildNumber = 0,
    [string] $Device,
    [string] $AdbServerHost = '127.0.0.1',
    [ValidateRange(1, 65535)][int] $AdbServerPort = 5037,
    [ValidateRange(0, 2147483647)][int] $AndroidUser = 0,
    [uri] $UpdateApkUrl,
    [switch] $BuildOnly,
    [switch] $Offline,
    [switch] $Profile,
    [string] $ShortPathToolchainRoot
)

$ErrorActionPreference = 'Stop'
$total = [Diagnostics.Stopwatch]::StartNew()
$root = (Resolve-Path -LiteralPath $SourceRoot).Path
$jdk = (Resolve-Path -LiteralPath $JavaHome).Path
$sdk = (Resolve-Path -LiteralPath $AndroidSdk).Path
$properties = (Resolve-Path -LiteralPath $SigningProperties).Path
$trusted = (Resolve-Path -LiteralPath $TrustedApk).Path
$java = Join-Path $jdk 'bin\java.exe'
$aapt = Join-Path $sdk 'build-tools\36.0.0\aapt2.exe'
$signer = Join-Path $sdk 'build-tools\36.0.0\lib\apksigner.jar'
$adb = Join-Path $sdk 'platform-tools\adb.exe'
$package = 'app.wegram.android.beta'
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'build\wegram-dev' }
if ($UpdateApkUrl -and ($UpdateApkUrl.Scheme -ne 'https' -or $UpdateApkUrl.UserInfo -or $UpdateApkUrl.Fragment)) {
    throw 'The test feed APK must use a plain HTTPS URL without credentials or a fragment.'
}
if (!$BuildOnly -and !$Device) { throw 'Supply the exact device serial returned by adb devices.' }
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$output = (Resolve-Path -LiteralPath $OutputDirectory).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$log = Join-Path $output "gradle-$stamp.log"
$gradleProject = $root
$vMapped = $false
$wMapped = $false
$previous = @{}
foreach ($name in 'JAVA_HOME', 'ANDROID_HOME', 'ANDROID_SDK_ROOT', 'GRADLE_USER_HOME', 'WEGRAM_DEV_PROPERTIES_FILE', 'CMAKE_BUILD_PARALLEL_LEVEL', 'PATH') {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

function Get-PackageInfo([string] $Path) {
    $record = @(& $aapt dump badging $Path)
    if ($LASTEXITCODE -ne 0) { throw 'aapt2 could not inspect the APK.' }
    $header = $record | Where-Object { $_ -like 'package: *' } | Select-Object -First 1
    if ($header -notmatch "name='app\.wegram\.android\.beta' versionCode='(\d+)' versionName='([^']+)'") {
        throw 'APK application ID or version metadata differs from Wegram Public Beta.'
    }
    [pscustomobject]@{ Code = [int64]$Matches[1]; Name = $Matches[2]; Badging = $record }
}

function Get-Signer([string] $Path) {
    $record = (& $java -jar $signer verify --print-certs $Path) -join "`n"
    $certificates = [regex]::Matches($record, '(?mi)^Signer #\d+ certificate SHA-256 digest:\s*([0-9a-f]{64})\s*$')
    if ($LASTEXITCODE -ne 0 -or $certificates.Count -ne 1) { throw 'Expected one verified APK release signer.' }
    $certificates[0].Groups[1].Value.ToLowerInvariant()
}

$baseline = Get-PackageInfo $trusted
$expectedSigner = Get-Signer $trusted
try {
    $env:JAVA_HOME = $jdk
    $env:ANDROID_HOME = $sdk
    $env:ANDROID_SDK_ROOT = $sdk
    $env:WEGRAM_DEV_PROPERTIES_FILE = $properties
    $env:CMAKE_BUILD_PARALLEL_LEVEL = [string]$Workers
    if ($GradleUserHome) { $env:GRADLE_USER_HOME = (Resolve-Path -LiteralPath $GradleUserHome).Path }
    if ($ShortPathToolchainRoot) {
        $toolRoot = (Resolve-Path -LiteralPath $ShortPathToolchainRoot).Path
        if ((Join-Path $toolRoot 'toolchain\android-sdk') -ine $sdk -or (Split-Path -Leaf $root) -ne 'ChelpAndroid') {
            throw 'Short-path mode expects a ChelpAndroid checkout and a toolchain/android-sdk directory.'
        }
        if ((Test-Path 'V:\') -or (Test-Path 'W:\') -or (Test-Path (Join-Path $root 'local.properties'))) {
            throw 'Short-path mode needs unused V: and W: drives and no local.properties SDK override.'
        }
        & subst.exe V: (Split-Path -Parent $root)
        if ($LASTEXITCODE -ne 0) { throw 'Could not map V: for the build.' }
        $vMapped = $true
        & subst.exe W: $toolRoot
        if ($LASTEXITCODE -ne 0) { throw 'Could not map W: for the Android SDK.' }
        $wMapped = $true
        $gradleProject = 'V:\ChelpAndroid'
        $env:ANDROID_HOME = $env:ANDROID_SDK_ROOT = 'W:\toolchain\android-sdk'
        if ($env:GRADLE_USER_HOME -ieq (Join-Path $toolRoot 'toolchain\gradle-cache')) {
            $env:GRADLE_USER_HOME = 'W:\toolchain\gradle-cache'
        }
        $env:PATH = 'W:\toolchain\git\cmd;W:\toolchain\python;W:\toolchain\nasm;W:\toolchain\android-sdk\cmake\3.22.1\bin;' + $env:PATH
    }

    $gradleArgs = @(':TMessagesProj_App:assembleAfatWegramDev', '--daemon', '--build-cache', '--no-parallel', '--console=plain', '--stacktrace',
        "--max-workers=$Workers", "-Dorg.gradle.jvmargs=-Xmx${HeapGiB}g -XX:MaxMetaspaceSize=1g -XX:ActiveProcessorCount=$Workers -Dfile.encoding=UTF-8",
        '-Pkotlin.compiler.execution.strategy=in-process', '-PwegramPublicBeta=true', '-PwegramDev=true',
        '-Pandroid.injected.build.abi=arm64-v8a', '-Pandroid.injected.testOnly=false')
    if ($Offline) { $gradleArgs += '--offline' }
    if ($Profile) { $gradleArgs += @('--profile', '--info') }
    if ($ShortPathToolchainRoot) { $gradleArgs += '--no-watch-fs' }
    if ($BuildNumber) { $gradleArgs += "-PAPP_VERSION_CODE=$BuildNumber" }
    "Gradle log $log"
    $compile = [Diagnostics.Stopwatch]::StartNew()
    Push-Location $gradleProject
    try {
        $ErrorActionPreference = 'Continue'
        & '.\gradlew.bat' @gradleArgs *> $log
        $status = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = 'Stop'
        Pop-Location
        $compile.Stop()
    }
    Select-String -LiteralPath $log -Pattern '^BUILD (SUCCESSFUL|FAILED)' | ForEach-Object Line
    if ($status -ne 0) { throw "Gradle failed. See $log" }
} finally {
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
    if ($wMapped) { & subst.exe W: /D }
    if ($vMapped) { & subst.exe V: /D }
}

$verification = [Diagnostics.Stopwatch]::StartNew()
$built = Join-Path $root 'TMessagesProj_App\build\outputs\apk\afat\wegramDev\app.apk'
if (!(Test-Path -LiteralPath $built)) { $built = Join-Path $root 'TMessagesProj_App\build\intermediates\apk\afat\wegramDev\app.apk' }
$apk = Get-Item -LiteralPath $built
$info = Get-PackageInfo $apk.FullName
if ($info.Code -lt $baseline.Code -or @($info.Badging -match "^native-code: 'arm64-v8a'\s*$").Count -ne 1 -or
    @($info.Badging -match '^application-debuggable').Count -ne 0 -or (Get-Signer $apk.FullName) -ne $expectedSigner) {
    throw 'The development APK must be ARM64, cover the trusted build and use its release certificate.'
}
$hash = (Get-FileHash -LiteralPath $apk.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
$asset = Join-Path $output "Wegram-dev-$($info.Name)-$($info.Code)-$($hash.Substring(0, 12))-arm64.apk"
if (!(Test-Path -LiteralPath $asset)) { Copy-Item -LiteralPath $apk.FullName -Destination $asset }
if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ine $hash) { throw 'Staged APK checksum differs.' }
if ($UpdateApkUrl) {
    if ($info.Code -le $baseline.Code) { throw 'Update feeds require a version code greater than the trusted APK.' }
    $feed = Join-Path $output "update-$($info.Code)-$($hash.Substring(0, 12)).json"
    [ordered]@{ packageName = $package; versionCode = $info.Code; apkUrl = $UpdateApkUrl.AbsoluteUri; sha256 = $hash; sizeBytes = $apk.Length } |
        ConvertTo-Json | Set-Content -LiteralPath $feed -Encoding ascii
    "Test update manifest $feed"
}
$verification.Stop()

$install = [Diagnostics.Stopwatch]::StartNew()
$installResult = 'build-only'
$launchSeconds = $null
if (!$BuildOnly) {
    $adbArgs = @('-H', $AdbServerHost, '-P', $AdbServerPort, '-s', $Device)
    if ((& $adb @adbArgs get-state) -ne 'device' -or $LASTEXITCODE -ne 0) { throw 'The selected ADB device is unavailable.' }
    $installed = @(& $adb @adbArgs shell pm path --user $AndroidUser $package)
    $installedHash = $null
    if ($installed.Count -eq 1 -and $installed[0].Trim() -match '^package:(/data/app/[A-Za-z0-9._~/=+\-]+/base\.apk)$') {
        $path = $Matches[1]
        $installedHash = ((& $adb @adbArgs shell sha256sum $path) -split '\s+')[0]
    }
    if ($installedHash -ieq $hash) {
        $installResult = 'identical-apk'
    } else {
        & $adb @adbArgs install --user $AndroidUser -r $asset
        if ($LASTEXITCODE -ne 0) { throw 'ADB could not update the selected device.' }
        $installed = @(& $adb @adbArgs shell pm path --user $AndroidUser $package)
        if ($installed.Count -ne 1 -or $installed[0].Trim() -notmatch '^package:(/data/app/[A-Za-z0-9._~/=+\-]+/base\.apk)$') {
            throw 'Could not resolve the installed standalone APK.'
        }
        $path = $Matches[1]
        if (((& $adb @adbArgs shell sha256sum $path) -split '\s+')[0] -ine $hash) { throw 'Installed APK checksum differs.' }
        $installResult = 'updated'
    }
    $install.Stop()
    $launch = [Diagnostics.Stopwatch]::StartNew()
    $entry = (& $adb @adbArgs shell cmd package resolve-activity --brief --user $AndroidUser -a android.intent.action.MAIN -c android.intent.category.LAUNCHER $package | Select-Object -Last 1).Trim()
    if ($entry -notmatch '^app\.wegram\.android\.beta/[A-Za-z0-9_.$]+$') { throw 'No launcher activity found for Wegram.' }
    $started = (& $adb @adbArgs shell am start -W --user $AndroidUser -n $entry) -join "`n"
    if ($LASTEXITCODE -ne 0 -or $started -notmatch '(?mi)^Status: ok\s*$') { throw 'Android did not launch Wegram.' }
    $launchSeconds = [math]::Round($launch.Elapsed.TotalSeconds, 2)
} else { $install.Stop() }

[ordered]@{
    apk = $asset; sha256 = $hash; signer_sha256 = $expectedSigner; version_code = $info.Code
    apk_bytes = $apk.Length; gradle_seconds = [math]::Round($compile.Elapsed.TotalSeconds, 2)
    package_verification_seconds = [math]::Round($verification.Elapsed.TotalSeconds, 2)
    install = $installResult; install_seconds = [math]::Round($install.Elapsed.TotalSeconds, 2)
    launch_seconds = $launchSeconds; total_seconds = [math]::Round($total.Elapsed.TotalSeconds, 2); gradle_log = $log
} | ConvertTo-Json | Tee-Object -FilePath (Join-Path $output "receipt-$stamp.json")
