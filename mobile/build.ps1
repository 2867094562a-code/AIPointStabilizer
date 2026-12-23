param([string]$Sdk = $env:ANDROID_HOME, [string]$Tools = '34.0.0', [string]$Weights="$env:LOCALAPPDATA\AIPointStabilizer\rife-v4.6", [switch]$ReuseNative)
$ErrorActionPreference = 'Stop'
if (!$Sdk) { throw 'Set ANDROID_HOME or supply -Sdk.' }
$bt = Join-Path $Sdk "build-tools\$Tools"
$api = Join-Path $Sdk "platforms\android-34\android.jar"
$dest = Join-Path $PSScriptRoot 'build'
$sign = Join-Path $PSScriptRoot '..\scratch\test-sign'
$gen = Join-Path $dest ([guid]::NewGuid().ToString())
$classes = Join-Path $gen 'classes'
# Only clean up the fresh staging directory created for this invocation.
if (Test-Path -LiteralPath $gen) { throw 'Build directory already exists.' }
try {
New-Item -ItemType Directory -Force $dest,$sign,$gen,$classes | Out-Null
if (!$env:JAVA_HOME){ $env:JAVA_HOME = Split-Path (Split-Path (Get-Command javac).Source) }
$bin = Join-Path $env:JAVA_HOME 'bin'
function Invoke-AndroidBuild([string]$file, [string[]]$params) {
    & $file @params
    if ($LASTEXITCODE) {throw "$file failed"}
}
if(!$ReuseNative){ & "$PSScriptRoot\native\build.ps1" }
$assets=New-Item -ItemType Directory -Force "$gen\assets"
Copy-Item "$PSScriptRoot\licenses\*.txt" $assets
$check=@{'flownet.param'='724569596bcd1e7b9fa50455c604777ebed99746d2ef40aa86e31b5725f1053c';'flownet.bin'='f334ed2260149ce0188a6dcf049844e8b0cdd912e01cbcfb63553157d2508958'}
foreach($part in $check.Keys){
    $file="$gen\assets\$part"
    if(Test-Path "$Weights\$part"){Copy-Item "$Weights\$part" $file}
    else{Invoke-WebRequest "https://raw.githubusercontent.com/nihui/rife-ncnn-vulkan/a7532fc3f9f8f008cd6eecd6f2ffe2a9698e0cf7/models/rife-v4.6/$part" -OutFile $file}
    if((Get-FileHash $file).Hash -ne $check[$part]){throw 'Unexpected model'}
}
Copy-Item "$dest\lib" $gen -Recurse
Push-Location $gen
try {
    Invoke-AndroidBuild "$bt\aapt2.exe" @('compile','--dir',"$PSScriptRoot\res",'-o','res.zip')
    $resources=New-Item -ItemType Directory -Path "$gen\generated"
    Invoke-AndroidBuild "$bt\aapt2.exe" @('link','--java',$resources.FullName,'--manifest',"$PSScriptRoot\AndroidManifest.xml",'-I',$api,'-o','base.apk','-A',"$gen\assets",'res.zip')
    $src = @((Get-ChildItem "$PSScriptRoot\src\*.java").FullName) + @((Get-ChildItem $resources.FullName -Filter R.java -Recurse).FullName)
    Invoke-AndroidBuild "$bin\javac.exe" (@('-encoding','UTF-8','-source','8','-target','8','-bootclasspath',"$api;$bt\core-lambda-stubs.jar",'-d',$classes)+$src)
    Invoke-AndroidBuild "$bin\jar.exe" @('cf','code.jar','-C',$classes,'.')
    Invoke-AndroidBuild "$bin\java.exe" @('-cp',"$bt\lib\d8.jar",'com.android.tools.r8.D8','--min-api','29','--lib',$api,'code.jar')
    Invoke-AndroidBuild "$bt\aapt.exe" @('add','base.apk','classes.dex','lib/arm64-v8a/libapflow.so','lib/x86_64/libapflow.so')
    Invoke-AndroidBuild "$bt\zipalign.exe" @('-f','4','base.apk','aligned.apk')
    $ks = Join-Path $sign 'test.p12'
    $secret = Join-Path $sign 'password'
    if (!(Test-Path $ks)) {
        [IO.File]::WriteAllText($secret,[guid]::NewGuid().ToString('N'))
        Invoke-AndroidBuild "$bin\keytool.exe" @('-genkeypair','-alias','test','-keystore',$ks,'-keyalg','RSA','-keysize','2048','-validity','3650','-dname','CN=AI Point Test','-storepass:file',$secret)
    }
    $apk = Join-Path $dest 'AI-Point-0.10.2-test.apk'
    $signer = "$bt\lib\apksigner.jar"
    Invoke-AndroidBuild "$bin\java.exe" @('-jar',$signer,'sign','--ks',$ks,'--ks-pass',"file:$secret",'--out',$apk,'aligned.apk')
    Invoke-AndroidBuild "$bin\java.exe" @('-jar',$signer,'verify','--verbose',$apk)
    Write-Output $apk
} finally { Pop-Location }
} finally {
    if (Test-Path -LiteralPath $gen) {
        $root = (Resolve-Path -LiteralPath $dest).Path
        $stage = (Resolve-Path -LiteralPath $gen).Path
        if ($stage -ne [IO.Path]::GetFullPath($gen) -or
            (Split-Path -LiteralPath $stage) -ne $root -or
            (Split-Path $stage -Leaf) -notmatch '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$' -or
            (Get-Item -LiteralPath $root).LinkType -or
            (Get-Item -LiteralPath $stage).LinkType -or
            (Get-ChildItem -LiteralPath $stage -Recurse -Force -Attributes ReparsePoint)) {
            throw 'Unexpected build staging path, leaving it intact.'
        }
        Remove-Item -LiteralPath $stage -Recurse
    }
}
