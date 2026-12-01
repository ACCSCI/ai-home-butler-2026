# 验收与复现清单

用途：把作品里每一条“已经能跑”的说法，变成一条别人（或 12-12 内部检查时的自己）能复现的命令。
命令都在 Windows PowerShell 7 下验证过；板子 IP 会随 DHCP 变化，`scripts/nanoctl.ps1` 会自动从
`private/board-ip.txt` 或公网中继解析，不必手改。

## 0. 环境

| 项 | 值 |
| --- | --- |
| 板子 | Arduino Nano ESP32，USB 枚举为 COM3（`VID_303A&PID_1001`） |
| 板子 IP | 2026-12-01 为 `192.168.10.105`（公网中继 `/api/status` 可查最新值） |
| MAX 控制台 | MAX32625PICO 的 CDC 串口，当前为 COM16，115200 |
| ESP-IDF | 5.5.4，`. .\scripts\idf-shell.ps1 -BuildOnly` |
| ARM 工具链 | `arm-none-eabi-gcc` 14.2.Rel1 + GNU make 4.4.1 |
| 云 | Cloudflare 账号，zone `accsci.top`，Worker `nano-relay` |

## 1. 公网入口与鉴权

```powershell
# 1) 未登录的浏览器路径：302 到登录页
Invoke-WebRequest 'https://relay.accsci.top/' -Headers @{Accept='text/html'} -MaximumRedirection 0
#    期望 302，Location: /login

# 2) 登录页可匿名打开
(Invoke-WebRequest 'https://relay.accsci.top/login').StatusCode   # 期望 200

# 3) 未登录的 API：401 + 登录地址
Invoke-WebRequest 'https://relay.accsci.top/api/status' -SkipHttpErrorCheck
#    期望 401 {"error":"relay_auth_required","login":"https://relay.accsci.top/login"}

# 4) 带 owner token 的机器间调用：板子真实状态
$s = Get-Content private\relay-secrets.json -Raw | ConvertFrom-Json
Invoke-RestMethod 'https://relay.accsci.top/api/status' -Headers @{Authorization="Bearer $($s.owner_token)"}
#    期望 wifi_connected:true, ip 为当前板子地址
```

邮箱验证码登录：浏览器打开 <https://relay.accsci.top/login>，填 `marco_taylor@foxmail.com` →
收信（发件人 `nano@accsci.top`）→ 输码 → 落到控制台；`/logout` 后 `/api/status` 立刻 401。

## 2. 板载管理面（局域网直连）

```powershell
.\scripts\nanoctl.ps1 status
# 期望 {"wifi_connected":true,"ip":"192.168.10.105",...,"ap_active":false}
```

浏览器访问 `https://<板子 IP>/`，owner 登录后能看到 Wi-Fi、IP、存储 `/fatfs`、模型配置。
证书是自签的（SAN 只有 `nano-claw.local`），浏览器需要点一次继续；`nanoctl` 已跳过校验。

## 3. 局域网发现与控制

```powershell
# 让 Agent 扫描（串口或网页聊天都行）
.\scripts\nanoctl.ps1 ask "扫描局域网里的设备"
# 期望工具调用返回 hosts[]，含 ip / tcp_responded / open_ports
```

端点只扫 22/80/443（`cap_lan.c:23`），所以被管设备必须在这三个端口上监听；PC 侧模拟器
`scripts/taishan/simulator/device_service.py` 需要跑在 80 端口。

对照证据：`GET /devices` 200、`PUT /devices/lamp?on=true` 200，电脑侧读到的 `updated_at`
与板上回读一致（见 `docs/devlog/2026-11-26-nano-cloud-relay.md`）。

## 4. 在线聊天（公网 WebSocket 桥）

```powershell
cd web\relay
node test\ws-bridge-test.mjs
# 期望收到 recv#1（开场白）与 recv#2（对本次消息的回复）
```

并发与重开：`node test\ws-bridge-pair.mjs`（两个桥都保持）、`node test\ws-bridge-reopen.mjs`
（连开 3 次无泄漏）。已知边界：固件 `RELAY_WS_MAX_BRIDGES 2`，第三个浏览器会拿到 `busy`。

## 5. MAX32666FTHR（**不需要焊接**的部分）

```powershell
# 交互式控制台（占用 COM16，退出前不能烧录）
.\scripts\max-console.ps1
```

| 输入 | 期望 |
| --- | --- |
| `?` | 命令帮助 |
| `s` | `state=... uptime=... btn=...` |
| `a` | 开始一次 15 s 审批，蓝灯闪 |
| `y` | 模拟短按 → `result=approved waited=...`，灯变绿蓝 |
| `n` | 模拟长按 → `result=denied waited=...`，红灯 0.6 s |
| `h` | 模拟 Nano 心跳 → 绿灯常亮（链路态） |

看门狗：停止发心跳 3 s 后串口打印 `link lost (3.0 s since last frame)`，灯红灯闪。

重新烧录（**先退出控制台**）：

```powershell
cd firmware\max32666
make -j8
pyocd pack install MAX32665
pyocd flash -t MAX32665 -e chip build/max32666.elf
```

## 6. Nano 侧 `cap_max`（链路未接也能验）

串口（COM3）或网页聊天输入：

```
max status
# 期望 {"ok":true,"link":false,"uart_ready":true,...,"tx_frames":N,
#       "hint":"MAX32666 not answering: check JH3 pins ..."}

cap call max_cli {"command_line":"max"}
# 期望返回帮助 JSON，证明能力面可被 Agent 调用
```

`link:false` 是当前预期（JH3 排针未焊，UART 线没接）。焊接后应变为 `link:true`，
并出现启动日志 `MAX32666 link up`。

## 7. 重新构建与部署

```powershell
# Nano
. .\scripts\idf-shell.ps1 -BuildOnly
cd firmware\esp-claw\application\edge_agent
idf.py reconfigure
idf.py build
idf.py -p COM3 app-flash

# 中继（本机需要代理才能连 Cloudflare）
cd web\relay
$env:HTTPS_PROXY='http://127.0.0.1:7897'
npx --yes wrangler@latest deploy
```

## 8. 还没做（需要焊接或拍摄）

- JH3 三针（GND / P0_9 / P0_10）焊接 → MAX ↔ Nano 实线联调。
- 真实按键按压的录屏（当前只有模拟按键与串口日志）。
- 成品照片、演示视频（脚本见 [demo-script.md](demo-script.md)）。
