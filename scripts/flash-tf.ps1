<#
Write a raw disk image (e.g. a Taishan Pi / Raspberry-Pi style .img) to an SD card.

RUNS AS ADMINISTRATOR. Raw writes to \\.\PhysicalDriveN are irreversible, so this
script refuses to touch anything that is not removable and refuses the system disk.

List candidates first:
    .\flash-tf.ps1 -List
Then write (note the exact disk number):
    .\flash-tf.ps1 -Image D:\EEworld\tmp\taishan\ubuntu-22.04-taishan.img -DiskNumber 2

Optional -Verify re-reads the whole card and compares SHA-256 (slow, but proves it).
#>
[CmdletBinding()]
param(
    [string]$Image,
    [int]$DiskNumber = -1,
    [switch]$List,
    [switch]$Verify,
    [switch]$Force
)

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Error '需要管理员权限：请用“以管理员身份运行”的 PowerShell 执行。'
        exit 2
    }
}

function Show-Disks {
    Get-Disk | Select-Object Number, FriendlyName, BusType, PartitionStyle,
        @{ n = 'SizeGB'; e = { [math]::Round($_.Size / 1GB, 1) } },
        @{ n = 'Boot'; e = { $_.IsBoot } },
        @{ n = 'System'; e = { $_.IsSystem } } | Format-Table -AutoSize
}

if ($List -or $DiskNumber -lt 0 -or -not $Image) {
    Show-Disks
    Write-Output ''
    Write-Output '用法: .\flash-tf.ps1 -Image <img路径> -DiskNumber <上面的Number> [-Verify]'
    exit 0
}

Assert-Admin

if (-not (Test-Path -LiteralPath $Image)) { Write-Error "镜像不存在: $Image"; exit 3 }
$img = Get-Item -LiteralPath $Image

$disk = Get-Disk -Number $DiskNumber -ErrorAction SilentlyContinue
if (-not $disk) { Write-Error "找不到磁盘 $DiskNumber"; Show-Disks; exit 4 }

Write-Output ('目标盘 #{0}  {1}  {2} GB  BusType={3}  Boot={4}  System={5}' -f `
        $disk.Number, $disk.FriendlyName, [math]::Round($disk.Size / 1GB, 1), $disk.BusType, $disk.IsBoot, $disk.IsSystem)

# 硬性安全阀
if ($disk.IsSystem -or $disk.IsBoot) { Write-Error '拒绝写入系统盘/引导盘。'; exit 5 }
if ($disk.BusType -notin @('SD', 'USB', 'MMC') -and -not $Force) {
    Write-Error ("拒绝写入非可移动磁盘 (BusType={0})。确认无误可加 -Force。" -f $disk.BusType); exit 6
}
if ($disk.Size -lt $img.Length) {
    Write-Error ('卡太小：卡 {0} GB < 镜像 {1} GB' -f [math]::Round($disk.Size / 1GB, 1), [math]::Round($img.Length / 1GB, 1)); exit 7
}

Write-Output ('镜像: {0} ({1:N0} MB)' -f $img.Name, ($img.Length / 1MB))
Write-Output '5 秒后开始写入，期间不要拔卡 (Ctrl+C 可取消)…'
Start-Sleep -Seconds 5

$path = "\\.\PhysicalDrive$DiskNumber"
$chunk = 4MB
$buffer = New-Object byte[] $chunk
$written = 0L
$sw = [System.Diagnostics.Stopwatch]::StartNew()

$outStream = New-Object System.IO.FileStream($path, [System.IO.FileMode]::Open,
    [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::ReadWrite)
try {
    $inStream = [System.IO.File]::OpenRead($img.FullName)
    try {
        while (($read = $inStream.Read($buffer, 0, $chunk)) -gt 0) {
            $outStream.Write($buffer, 0, $read)
            $written += $read
            if ($written % (64MB) -lt $chunk) {
                $pct = [math]::Round(100 * $written / $img.Length, 1)
                Write-Output ('  写入 {0}%  ({1:N0} / {2:N0} MB)' -f $pct, ($written / 1MB), ($img.Length / 1MB))
            }
        }
    }
    finally { $inStream.Dispose() }
    $outStream.Flush($true)
}
finally { $outStream.Dispose() }
$sw.Stop()
Write-Output ('写入完成: {0:N0} MB, 用时 {1:N0}s, 平均 {2:N1} MB/s' -f ($written / 1MB), $sw.Elapsed.TotalSeconds, ($written / 1MB / $sw.Elapsed.TotalSeconds))

if ($Verify) {
    Write-Output '正在回读校验整个卡（很慢，但能证明写入正确）…'
    $h1 = (Get-FileHash -LiteralPath $img.FullName -Algorithm SHA256).Hash
    $buffers = New-Object byte[] $chunk
    $in = New-Object System.IO.FileStream($path, [System.IO.FileMode]::Open,
        [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $remaining = $img.Length
        while ($remaining -gt 0) {
            $want = [int][math]::Min([int64]$chunk, $remaining)
            $got = $in.Read($buffers, 0, $want)
            if ($got -le 0) { break }
            [void]$sha.TransformBlock($buffers, 0, $got, $null, 0)
            $remaining -= $got
        }
        [void]$sha.TransformFinalBlock($null, 0, 0)
        $h2 = ($sha.Hash | ForEach-Object { $_.ToString('x2') }) -join ''
    }
    finally { $in.Dispose(); $sha.Dispose() }
    if ($h1 -eq $h2) { Write-Output "校验通过: $h1" } else { Write-Error "校验失败！源 $h1 / 卡 $h2" }
}

Write-Output '完成。把卡插回泰山派，上电即可。'
