# Dot-source this file from the repository root before idf.py commands.
param([switch]$BuildOnly)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$env:IDF_PATH = Join-Path $taskRoot 'tmp/idf554'
$env:PYTHONUTF8 = '1'
$env:IDF_VERSION = '5.5.4'
$env:IDF_TOOLS_PATH = 'C:\Espressif\tools'
$env:IDF_PYTHON_ENV_PATH = Join-Path $taskRoot 'tmp/idf554-python'
$taskPython = Join-Path $env:IDF_PYTHON_ENV_PATH 'Scripts/python.exe'
if (-not (Test-Path $taskPython)) { throw 'Project ESP-IDF Python environment is missing.' }
$env:PATH = (Split-Path $taskPython -Parent) + ';' + $env:PATH
if ($BuildOnly) {
    # A build does not need the unrelated RISC-V compiler or debug tools.
    $taskBuildTools = @(
        'C:/Espressif/tools/tools/xtensa-esp-elf/esp-14.2.0_20260121/xtensa-esp-elf/bin',
        'C:/Espressif/tools/tools/cmake/3.30.2/bin',
        'C:/Espressif/tools/tools/ninja/1.12.1',
        (Join-Path $env:IDF_PATH 'tools')
    )
    foreach ($taskTool in $taskBuildTools) {
        if (-not (Test-Path $taskTool)) { throw "Missing build tool: $taskTool" }
    }
    $env:PATH = ($taskBuildTools -join ';') + ';' + $env:PATH
    function global:idf.py { & $env:IDF_PYTHON_ENV_PATH/Scripts/python.exe $env:IDF_PATH/tools/idf.py @args }
} else {
    . (Join-Path $env:IDF_PATH 'export.ps1')
}
