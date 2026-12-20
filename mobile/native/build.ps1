param([string]$Ndk=$env:ANDROID_NDK_HOME)
$ErrorActionPreference='Stop'
$dest=Join-Path $PSScriptRoot '..\build'
$deps=Join-Path $dest 'deps'
$base=Join-Path $deps 'ncnn-20261020-android'
$zip=Join-Path $deps 'ncnn.zip'
New-Item -ItemType Directory -Force $deps | Out-Null
if(!(Test-Path "$base\arm64-v8a\lib\libncnn.a")){
    if(!(Test-Path $zip)){
        Invoke-WebRequest 'https://github.com/Tencent/ncnn/releases/download/20261020/ncnn-20261020-android.zip' -OutFile $zip
    }
    if((Get-FileHash $zip).Hash -ne '62a9edb493ceb42a5c9cbf2d3a79b3f44bff06c625134ffb64d183dcc42c25fc'){throw 'ncnn checksum error'}
    tar.exe -xf $zip -C $deps
    if($LASTEXITCODE){throw 'ncnn extraction failed'}
}
$clang=Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang++.exe'
foreach($pair in @(@('arm64-v8a','aarch64'),@('x86_64','x86_64'))){
    $abi=$pair[0];$dir=Join-Path $dest "lib\$abi"
    New-Item -ItemType Directory -Force $dir | Out-Null
    & $clang "--target=$($pair[1])-linux-android29" -fno-rtti -fPIC -shared -O3 -ffp-contract=fast -std=c++17 -fvisibility=hidden -ffunction-sections -fdata-sections -static-libstdc++ -fopenmp -static-openmp '-Wl,-z,max-page-size=16384,--gc-sections,--exclude-libs,ALL,--no-undefined' -s "-I$base\$abi\include\ncnn" "$PSScriptRoot\flow.cpp" "$base\$abi\lib\libncnn.a" -landroid -ljnigraphics -llog -o "$dir\libapflow.so"
    if($LASTEXITCODE){throw "Failed to build $abi"}
    Get-Item "$dir\libapflow.so" | Select-Object FullName,Length
}
