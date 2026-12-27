param([string]$Sdk=$env:ANDROID_HOME, [Parameter(Mandatory=$true)][string]$Serial)
$ErrorActionPreference='Stop'
$adb = "$Sdk\platform-tools\adb.exe"
$api = "$Sdk\platforms\android-34\android.jar"
$bt = "$Sdk\build-tools\34.0.0"
$dir = Join-Path $PSScriptRoot '..\build\tests'
New-Item -ItemType Directory -Force "$dir\classes" | Out-Null
Push-Location $dir
try {
    & javac -source 8 -target 8 -bootclasspath "$api;$bt\core-lambda-stubs.jar" -encoding UTF-8 -d classes "$PSScriptRoot\Check.java" "$PSScriptRoot\..\src\Advisor.java" "$PSScriptRoot\..\src\Motion.java" "$PSScriptRoot\..\src\Timeline.java" "$PSScriptRoot\..\src\Music.java" "$PSScriptRoot\..\src\Product.java" "$PSScriptRoot\..\src\Lid.java" "$PSScriptRoot\..\src\Subjects.java" "$PSScriptRoot\..\src\FrameTimes.java"
    if($LASTEXITCODE){throw 'Java tests failed to compile'}
    & "$env:JAVA_HOME\bin\jar.exe" cf test.jar -C classes .
    & java -cp "$bt\lib\d8.jar" com.android.tools.r8.D8 --min-api 29 --lib $api test.jar
    if($LASTEXITCODE){throw 'D8 failed'}
    & $adb -s $Serial push classes.dex /data/local/tmp/aps-test.dex
    & $adb -s $Serial shell 'CLASSPATH=/data/local/tmp/aps-test.dex app_process / studio.aipoint.mobile.Check'
    if($LASTEXITCODE){throw 'Android tests failed'}
}finally{Pop-Location}
