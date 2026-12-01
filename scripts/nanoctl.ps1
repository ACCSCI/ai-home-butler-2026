<#
PC-side CLI for the Nano ESP32 edge agent. Talks to the board's HTTPS API with
the owner credentials, so daily work does not need the USB serial cable.
Works on Windows PowerShell 5.1 and PowerShell 7+.

Usage (credentials default to private/web-security-owner.json):
  .\nanoctl.ps1 status
  .\nanoctl.ps1 ask "查看局域网设备"
  .\nanoctl.ps1 ask "把灯关掉" -Chat demo -Timeout 120
  .\nanoctl.ps1 config
  .\nanoctl.ps1 config llm_model=deepseek-v4.1-flash llm_base_url=https://opencode.ai/zen/v1
  .\nanoctl.ps1 restart

Optional: -Board 192.168.2.72 -User admin -Password <pw>
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Board = '',
    [string]$User = '',
    [string]$Password = '',
    [string]$Chat = 'pc_cli',
    [int]$Timeout = 90,
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)][string[]]$CmdArgs
)

$ErrorActionPreference = 'Stop'
$modern = $PSVersionTable.PSVersion.Major -ge 6

# Board IP is DHCP, so resolve it instead of hard-coding: explicit -Board, then
# $env:NANO_BOARD, then private/board-ip.txt, then the relay (it knows the live IP).
function Resolve-BoardIp {
    param([string]$Hint)

    if ($Hint) { return $Hint }
    if ($env:NANO_BOARD) { return $env:NANO_BOARD }

    $ipFile = Join-Path $PSScriptRoot '..\private\board-ip.txt'
    if (Test-Path $ipFile) {
        $cached = (Get-Content $ipFile -Raw).Trim()
        if ($cached) { return $cached }
    }

    $relaySecrets = Join-Path $PSScriptRoot '..\private\relay-secrets.json'
    if (Test-Path $relaySecrets) {
        try {
            $rs = Get-Content $relaySecrets -Raw | ConvertFrom-Json
            $resp = Invoke-RestMethod -Uri 'https://relay.accsci.top/api/status' `
                -Headers @{ Authorization = "Bearer $($rs.owner_token)" } -TimeoutSec 20
            if ($resp.ip) {
                Set-Content -Path $ipFile -Value $resp.ip -Encoding ASCII -NoNewline
                Write-Verbose "board ip $($resp.ip) from relay"
                return $resp.ip
            }
        } catch {
            Write-Verbose "relay lookup failed: $($_.Exception.Message)"
        }
    }

    return '192.168.2.72'
}

if (-not $modern) {
    # 5.1 has no -SkipCertificateCheck: trust the board's self-signed certificate.
    if (-not ('BoardTrustAll' -as [type])) {
        Add-Type -TypeDefinition @"
using System.Net;
using System.Security.Cryptography.X509Certificates;
public class BoardTrustAll : ICertificatePolicy {
    public bool CheckValidationResult(ServicePoint sp, X509Certificate cert, WebRequest req, int problem) { return true; }
}
"@
    }
    [System.Net.ServicePointManager]::CertificatePolicy = New-Object BoardTrustAll
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
}

$Board = Resolve-BoardIp -Hint $Board
Write-Verbose "board = $Board"

$ownerFile = Join-Path $PSScriptRoot '..\private\web-security-owner.json'
if ((!$User -or !$Password) -and (Test-Path $ownerFile)) {
    $owner = Get-Content $ownerFile -Raw | ConvertFrom-Json
    if (-not $User) { $User = $owner.username }
    if (-not $Password) { $Password = $owner.password }
}
if (-not $User -or -not $Password) {
    Write-Error 'Missing credentials: pass -User/-Password or provide private/web-security-owner.json'
    exit 2
}

$basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(("{0}:{1}" -f $User, $Password)))
$base = "https://$Board"

function Invoke-Board {
    param(
        [string]$Path,
        [string]$Method = 'GET',
        [object]$Body = $null,
        [hashtable]$Extra = @{}
    )
    $headers = @{ Authorization = "Basic $basic" }
    foreach ($k in $Extra.Keys) { $headers[$k] = $Extra[$k] }

    $p = @{ Uri = "$base$Path"; Method = $Method; Headers = $headers; TimeoutSec = 60 }
    if ($null -ne $Body) {
        $p.Body = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 8 }
        $p.ContentType = 'application/json'
    }
    if ($modern) {
        $p.SkipCertificateCheck = $true
        $p.UseBasicParsing = $true
        $r = Invoke-WebRequest @p -SkipHttpErrorCheck
        if ($r.StatusCode -ge 400) { throw ("HTTP {0}: {1}" -f $r.StatusCode, $r.Content) }
        return $r.Content
    }

    try {
        $r = Invoke-WebRequest @p -UseBasicParsing
        return $r.Content
    } catch {
        $resp = $_.Exception.Response
        if ($resp) {
            $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
            $text = $reader.ReadToEnd()
            throw ("HTTP {0}: {1}" -f [int]$resp.StatusCode, $text)
        }
        throw
    }
}

function Get-Csrf {
    ((Invoke-Board -Path '/api/security/session') | ConvertFrom-Json).csrf_token
}

function Ask-Agent([string]$text) {
    $csrf = Get-Csrf
    $ws = New-Object System.Net.WebSockets.ClientWebSocket
    $ws.Options.RemoteCertificateValidationCallback = { param($a, $b, $c, $d) $true }
    $ws.Options.SetRequestHeader('Authorization', "Basic $basic")
    $ct = [Threading.CancellationToken]::None
    try {
        $ws.ConnectAsync([uri]"wss://$Board/ws/webim", $ct).Wait(15000) | Out-Null
    } catch {
        throw "websocket connect failed: $($_.Exception.InnerException.Message)"
    }

    Invoke-Board -Path '/api/webim/send' -Method 'POST' `
        -Body @{ chat_id = $Chat; text = $text } -Extra @{ 'X-CSRF-Token' = $csrf } | Out-Null

    $buffer = New-Object byte[] 8192
    $sb = New-Object System.Text.StringBuilder
    $deadline = (Get-Date).AddSeconds($Timeout)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $seg = New-Object System.ArraySegment[byte] -ArgumentList @(, $buffer)
        $task = $ws.ReceiveAsync($seg, $ct)
        if (-not $task.Wait(1000)) { continue }
        $res = $task.Result
        if ($res.MessageType -eq [System.Net.WebSockets.WebSocketMessageType]::Close) { break }
        [void]$sb.Append([Text.Encoding]::UTF8.GetString($buffer, 0, $res.Count))
        if (-not $res.EndOfMessage) { continue }
        $raw = $sb.ToString(); [void]$sb.Clear()
        foreach ($line in ($raw -split "`n")) {
            $t = $line.Trim()
            if (-not $t.StartsWith('{')) { continue }
            try { $m = $t | ConvertFrom-Json } catch { continue }
            if ($m.role -ne 'assistant') { continue }
            if ($m.chat_id -and $m.chat_id -ne $Chat) { continue }
            if ($m.text) { Write-Output $m.text; $last = $m.text }
        }
        if ($last) { break }
    }
    $ws.Dispose()
    if (-not $last) { throw "no assistant reply within $Timeout s" }
}

$cmd = if ($CmdArgs -and $CmdArgs.Count -gt 0) { $CmdArgs[0] } else { 'status' }
$rest = if ($CmdArgs -and $CmdArgs.Count -gt 1) { $CmdArgs[1..($CmdArgs.Count - 1)] } else { @() }

switch ($cmd) {
    'status' { Invoke-Board -Path '/api/status' }
    'config' {
        if ($rest.Count -eq 0) {
            Invoke-Board -Path '/api/config'
        } else {
            $body = @{}
            foreach ($pair in $rest) {
                $i = $pair.IndexOf('=')
                if ($i -lt 1) { Write-Error "expected key=value, got '$pair'"; exit 2 }
                $body[$pair.Substring(0, $i)] = $pair.Substring($i + 1)
            }
            Invoke-Board -Path '/api/config' -Method 'POST' -Body $body -Extra @{ 'X-CSRF-Token' = (Get-Csrf) }
        }
    }
    'ask' {
        if ($rest.Count -eq 0) { Write-Error 'usage: nanoctl.ps1 ask "text"'; exit 2 }
        Ask-Agent ($rest -join ' ')
    }
    'restart' {
        Invoke-Board -Path '/api/restart' -Method 'POST' -Body @{} -Extra @{ 'X-CSRF-Token' = (Get-Csrf) } | Out-Null
        Write-Output 'restart requested'
    }
    default {
        Write-Output 'commands: status | config [k=v ...] | ask "text" | restart'
    }
}

