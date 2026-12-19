param([string]$InstallDir = 'E:\Apps\AIPointStabilizer',
      [string]$ShortcutName = 'AI Point Stabilizer')
$ErrorActionPreference = 'Stop'
$zip = Join-Path $PSScriptRoot 'dist\AIPointStabilizer-win64.zip'
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$link = Join-Path $desktop ($ShortcutName + '.lnk')
if (Test-Path -LiteralPath $InstallDir) { throw "Choose a new InstallDir. Existing installation: $InstallDir" }
if (Test-Path -LiteralPath $link) { throw "Choose a new ShortcutName. Existing link: $link" }
if (-not (Test-Path -LiteralPath $zip)) { throw 'Build the ZIP with build.ps1 first.' }
Get-Command ffmpeg.exe -ErrorAction Stop | Out-Null
New-Item -ItemType Directory -Path $InstallDir | Out-Null
tar.exe -xf $zip -C $InstallDir --strip-components 1
if ($LASTEXITCODE) { throw 'ZIP extraction failed' }
$exe = Join-Path $InstallDir 'AIPointStabilizer.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'Missing executable' }
if (-not (Test-Path -LiteralPath (Join-Path $InstallDir '_internal\cv2\cv2.pyd'))) { throw 'Missing OpenCV' }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $InstallDir
$shortcut.IconLocation = "$exe,0"
$shortcut.Save()
Write-Output $link
