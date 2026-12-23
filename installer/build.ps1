$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
    $fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
    $compiler=Join-Path $fw 'csc.exe'
    $cache=New-Item -ItemType Directory -Force -Path 'build\setup'
    $payload=Get-Item -LiteralPath 'dist\AIPointStabilizer'
    $manifest=Join-Path $cache 'files.txt'
    $entries=Get-ChildItem -LiteralPath $payload -Recurse -File | ForEach-Object {
        $hash=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        $hash+' '+$_.FullName.Substring($payload.FullName.Length+1)
    }
    [IO.File]::WriteAllLines($manifest,[string[]]$entries,[Text.UTF8Encoding]::new($false))
    $flags=@('/nologo','/codepage:65001','/optimize+','/target:winexe','/platform:x64','/win32icon:logo.ico',
        "/r:$fw\WPF\PresentationFramework.dll","/r:$fw\WPF\PresentationCore.dll","/r:$fw\WPF\WindowsBase.dll",
        '/r:System.Windows.Forms.dll','/r:System.Xaml.dll','/r:System.IO.Compression.dll',"/resource:$manifest,manifest")
    & $compiler @flags "/out:$cache\Uninstall.exe" '/define:REMOVE' '/resource:installer\Cleanup.ps1,cleanup' installer\Setup.cs
    if($LASTEXITCODE){throw 'Uninstaller compile failed'}
    $path='dist\AI-Point-Setup-0.11.1-x64.exe'
    & $compiler @flags "/out:$path" "/resource:$cache\Uninstall.exe,uninstaller" '/resource:mark.png,logo' '/resource:installer\Setup.xaml,layout' '/resource:dist\AIPointStabilizer-win64.zip,app' installer\Setup.cs
    if($LASTEXITCODE){throw 'Installer compile failed'}
    Get-FileHash $path -Algorithm SHA256
} finally {Pop-Location}
