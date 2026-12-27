$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '.venv\Scripts\python.exe'
& $python -m PyInstaller --noconfirm --onedir --windowed --icon logo.ico --add-data "mark.png;." --add-data "web;web" --add-data "exchange_data;exchange_data" --add-data ".venv\Lib\site-packages\cv2\data\haarcascade_frontalface_default.xml;cv2/data" --add-binary ".venv\Lib\site-packages\ncnn.libs\*.dll;ncnn.libs" --exclude-module PIL --name AIPointStabilizer main.py
if ($LASTEXITCODE) { throw "Build failed" }
$target = 'dist\AIPointStabilizer'
Copy-Item README.md,LAN.md $target
$docs = New-Item -ItemType Directory -Force "$target\docs"
Copy-Item docs\validation-0.11.0.md,docs\validation-0.11.3.md,docs\validation-0.11.3.csv $docs
if (-not (Test-Path "$target\_internal\ncnn\*.pyd")) { throw "ncnn missing" }
$site = '.venv\Lib\site-packages'
$lic = New-Item -ItemType Directory -Force "$target\licenses"
Copy-Item "$site\opencv_python_headless-*.dist-info\LICENSE*" $lic
Copy-Item "$site\numpy-*.dist-info\LICENSE.txt" "$lic\numpy.txt"
$base = & $python -c 'import sys; print(sys.base_prefix)'
Copy-Item "$base\LICENSE.txt" "$lic\python.txt"
Copy-Item "$site\ncnn-*.dist-info\licenses\LICENSE.txt" "$lic\ncnn.txt"
Copy-Item "$site\waitress-*.dist-info\LICENSE.txt" "$lic\waitress.txt"
Copy-Item "notices\*.txt" $lic
Copy-Item "$base\tcl\tk8.6\license.terms" "$lic\tk.txt"
tar.exe -a -cf dist\AIPointStabilizer-win64.zip -C dist AIPointStabilizer
if ($LASTEXITCODE) { throw "Packaging failed" }
