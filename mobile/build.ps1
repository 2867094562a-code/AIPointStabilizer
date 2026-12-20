param([string]$Sdk = $env:ANDROID_HOME, [string]$Tools = '34.0.0')
$ErrorActionPreference = 'Stop'
if (!$Sdk) { throw 'Set ANDROID_HOME or supply -Sdk.' }
$bt = Join-Path $Sdk "build-tools\$Tools"
$api = Join-Path $Sdk "platforms\android-34\android.jar"
$dest = Join-Path $PSScriptRoot 'build'
$sign = Join-Path $PSScriptRoot '..\scratch\test-sign'
$gen = Join-Path $dest ([guid]::NewGuid().ToString())
$classes = Join-Path $gen 'classes'
New-Item -ItemType Directory -Force $dest,$sign,$gen,$classes | Out-Null
if (!$env:JAVA_HOME){ $env:JAVA_HOME = Split-Path (Split-Path (Get-Command javac).Source) }
$bin = Join-Path $env:JAVA_HOME 'bin'
function Invoke-AndroidBuild([string]$file, [string[]]$params) {
    & $file @params
    if ($LASTEXITCODE) {throw "$file failed"}
}
Push-Location $gen
try {
    Invoke-AndroidBuild "$bt\aapt2.exe" @('compile','--dir',"$PSScriptRoot\res",'-o','res.zip')
    Invoke-AndroidBuild "$bt\aapt2.exe" @('link','--manifest',"$PSScriptRoot\AndroidManifest.xml",'-I',$api,'-o','base.apk','res.zip')
    $src = (Get-ChildItem "$PSScriptRoot\src\*.java").FullName
    Invoke-AndroidBuild "$bin\javac.exe" (@('-encoding','UTF-8','-source','8','-target','8','-bootclasspath',"$api;$bt\core-lambda-stubs.jar",'-d',$classes)+$src)
    Invoke-AndroidBuild "$bin\jar.exe" @('cf','code.jar','-C',$classes,'.')
    Invoke-AndroidBuild "$bin\java.exe" @('-cp',"$bt\lib\d8.jar",'com.android.tools.r8.D8','--min-api','29','--lib',$api,'code.jar')
    Invoke-AndroidBuild "$bt\aapt.exe" @('add','base.apk','classes.dex')
    Invoke-AndroidBuild "$bt\zipalign.exe" @('-f','4','base.apk','aligned.apk')
    $ks = Join-Path $sign 'test.p12'
    $secret = Join-Path $sign 'password'
    if (!(Test-Path $ks)) {
        [IO.File]::WriteAllText($secret,[guid]::NewGuid().ToString('N'))
        Invoke-AndroidBuild "$bin\keytool.exe" @('-genkeypair','-alias','test','-keystore',$ks,'-keyalg','RSA','-keysize','2048','-validity','3650','-dname','CN=AI Point Test','-storepass:file',$secret)
    }
    $apk = Join-Path $dest 'AI-Point-0.5-test.apk'
    $signer = "$bt\lib\apksigner.jar"
    Invoke-AndroidBuild "$bin\java.exe" @('-jar',$signer,'sign','--ks',$ks,'--ks-pass',"file:$secret",'--out',$apk,'aligned.apk')
    Invoke-AndroidBuild "$bin\java.exe" @('-jar',$signer,'verify','--verbose',$apk)
    Write-Output $apk
} finally { Pop-Location }
