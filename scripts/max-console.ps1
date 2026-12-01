<#
MAX32666FTHR 交互控制台（PICO CDC，默认 COM16）

用键盘直接给板子发单字符命令，同时实时显示板子打印的内容。

  a  模拟一条审批请求（15 s 超时）
  y  模拟短按（批准）        n  模拟长按（拒绝）
  h  模拟一次 Nano 心跳       l  切换绿灯
  s  打印状态                ?  帮助
  exit  退出（退出前会关串口）

注意：这个脚本占用 COM16，运行期间不能烧录；先 exit 再 pyocd flash。
#>
[CmdletBinding()]
param(
    [string]$Port = 'COM16',
    [int]$Baud = 115200
)

$sp = New-Object System.IO.Ports.SerialPort $Port, $Baud
$sp.ReadTimeout = 50
$sp.WriteTimeout = 1000
$sp.NewLine = "`r`n"

try {
    $sp.Open()
} catch {
    Write-Host "打不开 $Port ：$($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "MAX32666 控制台已连上 $Port @ $Baud" -ForegroundColor Cyan
Write-Host "  a=审批  y=短按批准  n=长按拒绝  h=心跳  l=绿灯  s=状态  ?=帮助  exit=退出" -ForegroundColor DarkGray
Write-Host ""

$line = New-Object System.Text.StringBuilder

while ($true) {
    try {
        if ($sp.BytesToRead -gt 0) {
            Write-Host -NoNewline $sp.ReadExisting()
        }
    } catch { }

    if ([Console]::KeyAvailable) {
        $k = [Console]::ReadKey($true)
        if ($k.Key -eq [ConsoleKey]::Enter) {
            $text = $line.ToString()
            $line.Clear() | Out-Null
            Write-Host ""
            if ($text.Trim() -eq 'exit') { break }
            try { $sp.Write($text.Trim() + "`r`n") } catch { }
            continue
        }
        if ($k.Key -eq [ConsoleKey]::Backspace) {
            if ($line.Length -gt 0) {
                $line.Length = $line.Length - 1
                Write-Host -NoNewline "`b `b"
            }
            continue
        }
        if (-not [char]::IsControl($k.KeyChar)) {
            [void]$line.Append($k.KeyChar)
            Write-Host -NoNewline $k.KeyChar
        }
    }

    Start-Sleep -Milliseconds 30
}

$sp.Close()
Write-Host ""
Write-Host "串口已关闭 $Port" -ForegroundColor Cyan
