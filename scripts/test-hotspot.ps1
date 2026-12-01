param([ValidateSet('status','start','restore')][string]$Action = 'status')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$taskProfile = [Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles() | Where-Object IsWlanConnectionProfile | Select-Object -First 1
if (!$taskProfile) { throw 'No Wi-Fi connection profile found' }
$taskManager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($taskProfile)
$taskConfig = $taskManager.GetCurrentAccessPointConfiguration()
$taskStatePath = Join-Path $PSScriptRoot '../private/hotspot-test-state.json'
function Wait-Result($Operation, $ResultType) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $task = $method.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    if (!$task.Wait(30000)) { throw 'Hotspot operation timed out' }
    return $task.Result
}
function Wait-Action($Operation) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and !$_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
    $task = $method.Invoke($null, @($Operation))
    if (!$task.Wait(30000)) { throw 'Hotspot configuration timed out' }
}
if ($Action -eq 'start') {
    if ($taskManager.TetheringOperationalState.ToString() -ne 'Off') { throw 'Hotspot already active; refusing to change another session' }
    $state = @{ ssid=$taskConfig.Ssid; password=$taskConfig.Passphrase; band=$taskConfig.Band.ToString(); was_on=$false }
    if (!(Test-Path -LiteralPath $taskStatePath)) { $state | ConvertTo-Json | Set-Content -LiteralPath $taskStatePath -Encoding UTF8 }
    $taskConfig.Band = [Windows.Networking.NetworkOperators.TetheringWiFiBand]::TwoPointFourGigahertz
    Wait-Action ($taskManager.ConfigureAccessPointAsync($taskConfig))
    $result = Wait-Result ($taskManager.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    if ($result.Status.ToString() -ne 'Success') { throw ('Start failed: ' + $result.Status) }
} elseif ($Action -eq 'restore') {
    $state = Get-Content -LiteralPath $taskStatePath -Raw | ConvertFrom-Json
    $result = Wait-Result ($taskManager.StopTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    if ($result.Status.ToString() -ne 'Success') { throw ('Stop failed: ' + $result.Status) }
    $taskConfig.Ssid = $state.ssid
    $taskConfig.Passphrase = $state.password
    $taskConfig.Band = [Enum]::Parse([Windows.Networking.NetworkOperators.TetheringWiFiBand], $state.band)
    Wait-Action ($taskManager.ConfigureAccessPointAsync($taskConfig))
    # Keep the private snapshot as evidence; no credentials go to stdout.
}
@{ state=$taskManager.TetheringOperationalState.ToString(); ssid=$taskConfig.Ssid; band=$taskConfig.Band.ToString(); clients=$taskManager.ClientCount } | ConvertTo-Json -Compress
