param([switch]$Offline)
$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$tools = Join-Path $project '.local\android'
$gradle = Join-Path $PSScriptRoot 'gradlew.bat'
$changed = @('ANDROID_HOME','JAVA_HOME','ANDROID_USER_HOME','GRADLE_USER_HOME','GRADLE_OPTS')
$old = @{}
foreach ($name in $changed) { $old[$name] = [Environment]::GetEnvironmentVariable($name,'Process') }
try {
    if (Test-Path "$tools\jdk\bin\java.exe") { $env:JAVA_HOME = "$tools\jdk" }
    if (Test-Path "$tools\sdk\platforms\android-35\android.jar") { $env:ANDROID_HOME = "$tools\sdk" }
    if (Test-Path "$tools\gradle\bin\gradle.bat") { $gradle = "$tools\gradle\bin\gradle.bat" }
    $env:ANDROID_USER_HOME = "$tools\profile"
    $env:GRADLE_USER_HOME = "$tools\cache"
    if ($env:HTTPS_PROXY -and !$Offline) {
        $proxy = [uri]$env:HTTPS_PROXY
        $env:GRADLE_OPTS = "$env:GRADLE_OPTS -Dhttps.proxyHost=$($proxy.Host) -Dhttps.proxyPort=$($proxy.Port)"
    }
    $opts = @('-p',$PSScriptRoot,'--console=plain',':app:testDebugUnitTest',':app:assembleDebug')
    if($Offline) { $opts += '--offline' }
    & $gradle @opts
    if($LASTEXITCODE -ne 0) { throw 'Android build failed.' }
    $apk = "$PSScriptRoot\app\build\outputs\apk\debug\app-debug.apk"
    $out = "$project\artifacts\S5"
    $name = 'Inspection-PDA-0.5.0-debug.apk'
    $tool = "$env:ANDROID_HOME\build-tools\34.0.0"
    & "$tool\apksigner.bat" verify --verbose $apk
    if($LASTEXITCODE -ne 0) { throw 'APK signature verification failed.' }
    $info = & "$tool\aapt.exe" dump badging $apk
    if($LASTEXITCODE -ne 0 -or $info[0] -notmatch "name='cn.inspection.pda.debug'") {throw 'Unexpected application ID.'}
    New-Item -ItemType Directory -Path $out -Force | Out-Null
    Copy-Item -LiteralPath $apk -Destination "$out\$name"
    $hash = (Get-FileHash -LiteralPath "$out\$name" -Algorithm SHA256).Hash
    "$hash  $name" | Set-Content "$out\SHA256SUMS.txt" -Encoding ascii
    Write-Output "$out\$name"
} finally {
    foreach ($name in $changed) { [Environment]::SetEnvironmentVariable($name,$old[$name],'Process') }
}
