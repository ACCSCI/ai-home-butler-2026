$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskUpstream = Join-Path $taskRoot 'firmware/esp-claw'
if (-not (Test-Path (Join-Path $taskUpstream 'application/edge_agent/CMakeLists.txt'))) {
    throw 'ESP-Claw is missing. Run git submodule update --init --recursive first.'
}
$taskBoard = Join-Path $taskUpstream 'application/edge_agent/boards/arduino/arduino_nano_esp32'
New-Item -ItemType Directory -Force $taskBoard | Out-Null
Copy-Item -Path (Join-Path $taskRoot 'firmware/boards/arduino_nano_esp32/*') -Destination $taskBoard -Force
Write-Output "Board overlay installed: $taskBoard"
