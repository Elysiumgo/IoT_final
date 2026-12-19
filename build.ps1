param([string]$Python = ".\.venv\Scripts\python.exe", [string]$Output = "dist")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Test-Path (Join-Path $Output "ZhiHou")) { throw "Choose an empty output directory with -Output" }
& $Python -m PyInstaller --onedir --name ZhiHou --distpath $Output --workpath "$Output/build" --specpath "$Output/spec" --add-data "$PSScriptRoot/static;static" --add-data "$PSScriptRoot/templates;templates" --add-data "$PSScriptRoot/Temperature_Pressure_Humidity_IoTData;Temperature_Pressure_Humidity_IoTData" --hidden-import amqtt.plugins.authentication --copy-metadata amqtt "$PSScriptRoot/station.py"
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
