<#
Generic serial console helper for bring-up work.

Examples:
  .\serial-console.ps1 -Port COM9 -Baud 1500000 -Seconds 20
  .\serial-console.ps1 -Port COM9 -Baud 1500000 -Send "root" -Seconds 3
  .\serial-console.ps1 -Port COM3 -Seconds 5 -Log ..\tmp\nano.log

Reads whatever the target prints, optionally sends one line first, and appends
everything to the log file. Never echoes a password: pass -Send only values you
are willing to have in the shell history and the log.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Port,
    [int]$Baud = 115200,
    [int]$Seconds = 10,
    [string]$Send = '',
    [string]$Log = '',
    [ValidateSet('None', 'Odd', 'Even', 'Mark', 'Space')][string]$Parity = 'None',
    [ValidateSet('One', 'Two')][string]$StopBits = 'One',
    [int]$DataBits = 8,
    [switch]$DtrAsserted,
    [switch]$RtsAsserted
)

$sp = New-Object System.IO.Ports.SerialPort $Port, $Baud, $Parity, $DataBits, $StopBits
$sp.ReadTimeout = 200
$sp.WriteTimeout = 1000
$sp.Encoding = [System.Text.Encoding]::UTF8
$sp.DtrEnable = [bool]$DtrAsserted
$sp.RtsEnable = [bool]$RtsAsserted

$builder = New-Object System.Text.StringBuilder
try {
    $sp.Open()
    Start-Sleep -Milliseconds 150
    [void]$sp.ReadExisting()
    if ($Send) {
        $sp.Write($Send + "`r`n")
    }
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try { [void]$builder.Append($sp.ReadExisting()) } catch { }
        Start-Sleep -Milliseconds 80
    }
}
catch {
    Write-Error "serial open/read failed on ${Port}: $($_.Exception.Message)"
    exit 1
}
finally {
    if ($sp.IsOpen) { $sp.Close() }
    $sp.Dispose()
}

$text = $builder.ToString()
if ($Log) {
    $dir = Split-Path -Parent $Log
    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    Add-Content -Path $Log -Value ("`n===== {0} {1}@{2} {3} =====`n" -f (Get-Date -Format 's'), $Port, $Baud, $Send) -Encoding UTF8
    Add-Content -Path $Log -Value $text -Encoding UTF8
}
Write-Output $text
