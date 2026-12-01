# MAX32666FTHR 边缘控制器

Nano ESP32 的硬件协处理器。做 Nano 做不了/不该做的事：

| 能力 | 为什么放在 MAX 上 |
|---|---|
| RGB 状态灯 | 不占用 Nano 的 GPIO，且掉电重启后仍能保持状态 |
| 实体按键确认 | 高风险动作（开门锁、断电、转账）必须人手按一下 |
| 心跳 + 看门狗 | Nano 挂了，MAX 还能亮红灯、报警、留日志 |
| microSD 审计（后续） | 板上有 SDHC 口，事件落盘不占 Nano 的 FATFS |

设计说明见 `docs/architecture.md`，接线图见 `docs/assets/wiring-max32666.png`。

## 硬件

- 板子：**MAX32666FTHR#**（Cortex-M4F 96 MHz，1 MB Flash，560 KB SRAM）
- 调试器：套件里的 **MAX32625PICO**（插上电脑后出现 `DAPLINK` 盘 + CDC 串口）
- **两块板都要插自己的 USB**：PICO 只负责 SWD，不给目标板供电；FTHR 不插 USB 时 SWD 会报
  `SWD/JTAG communication failure (No ACK)`。

### 接线（Nano ESP32 ↔ MAX32666FTHR）

| 信号 | MAX32666FTHR | 方向 | Nano ESP32 |
|---|---|---|---|
| Nano 发 / MAX 收 | JH3 Pin3 `P0_10`（UART0 RX） | ← | `D1`（TX） |
| MAX 发 / Nano 收 | JH3 Pin2 `P0_9`（UART0 TX） | → | `D0`（RX） |
| 地 | JH3 Pin1（也可是 Pin13） | — | `GND` |

- 只连 3 根线；`3V3` 两边都不要接（各自有稳压器，互连会倒灌）。
- 电平都是 3.3 V，不需要电平转换。

## 构建

依赖：`arm-none-eabi-gcc`（14.2 实测可用）、GNU make、[MSDK](https://github.com/analogdevicesinc/msdk)（本仓库放在
`D:\EEworld\vendor\msdk`，已 gitignore）。

```powershell
$env:PATH = "C:\Program Files (x86)\Arm GNU Toolchain arm-none-eabi\14.2 rel1\bin;$env:PATH"
cd D:\EEworld\firmware\max32666
make -j8            # 产物 build/max32666.elf
```

当前占用：FLASH 44,668 B / 1 MB（4.26%），SRAM 3,380 B / 560 KB。

## 烧录

```powershell
pyocd pack install MAX32665          # 只需一次：装 Maxim 的 CMSIS-Pack（带正确的 flash 算法）
pyocd flash -t MAX32665 -e chip build/max32666.elf
```

⚠️ **必须用 pack 里的 `MAX32665`，不要用 pyocd 内建的 `max32666`**：内建的 flash 算法会报
`flash algorithm overflowed stack (4096 bytes)`，只写进前 1 KB，芯片根本没跑起来。
DAPLink 拖放（把 .bin 拖进 `DAPLINK` 盘）在这块板上也会 `transfer timed out`，同样不可用。

- 探针：`Arm CMSIS-DAP v1 041617011ab8caab…`（`0D28:0204`）
- MSDK 的 TARGET 名是 `MAX32665`（板子是 MAX32666FTHR，家族命名）
- 串口：**COM16**，115200 8N1 —— PICO 的 CDC 已经把目标板的控制台 UART1 桥过来了

## 串口协议 v2（MAX ↔ Nano）

115200 8N1，小端，MAX 主动发心跳，Nano 下发命令。

```
帧 = A5 5A | type(1) | len(1) | payload(len) | crc16(2, CCITT-FALSE)
     crc 覆盖 type + len + payload
```

| type | 名称 | 方向 | payload |
|---|---|---|---|
| `0x01` | heartbeat | MAX → Nano | `uptime_ms(4) | leds(1) | btn(1) | flags(1)`，1 Hz |
| `0x02` | nano_ping | Nano → MAX | `seq(1)`，MAX 回 `0x03` 同 seq |
| `0x03` | nano_pong | MAX → Nano | `seq(1)` |
| `0x10` | approval_req | Nano → MAX | `id(1) | ttl_s(1) | text_len(1) | text(≤32)` |
| `0x11` | approval_resp | MAX → Nano | `id(1) | result(1) | waited_ms(2)` |
| `0x20` | led_set | Nano → MAX | `color(1: 0=红 1=蓝 2=绿) | on(1)` |
| `0x21` | led_ack | MAX → Nano | `ok(1)` |

- `leds` 位图：bit0 红、bit1 蓝、bit2 绿。
- `flags`：bit0 链路正常、bit1 有审批待确认、bit2 按键正被按住。
- `result`：`0` 超时、`1` 批准、`2` 拒绝、`3` 忙（已有一条在等确认）。

### 显示与按键

| 状态 | 灯 |
|---|---|
| 还没连过 Nano | 三色轮转（“板子活着”） |
| 链路正常 | 绿灯常亮 |
| 等待人工确认 | 蓝灯闪 |
| 刚批准 / 刚拒绝 | 绿+蓝 / 红灯亮 0.6 s |
| 3 s 没收到 Nano 帧 | 红灯闪（看门狗） |

审批进行中：**短按 SW1 = 批准，按住 ≥1.2 s = 拒绝**，不按到 ttl 超时 = 超时。

### 没有 Nano 时怎么自测

COM16 的控制台支持单字符命令（回车执行）：

| 键 | 作用 |
|---|---|
| `a` | 模拟一条审批请求（ttl 15 s） |
| `y` / `n` | 模拟短按（批准）/ 长按（拒绝） |
| `h` | 模拟一次 Nano 心跳（把链路点亮） |
| `l` | 切换绿灯 |
| `s` | 打印状态（含 uptime） |
| `?` | 帮助 |

脚本：`tmp/max_poll.py`（超时路径）、`tmp/max_approval_test.py`（批准/拒绝/断链路径）。

## 对端：Nano 侧 `cap_max`（2026-12-01 已完成）

Nano 侧不再需要手工 `uart` 测试：`firmware/esp-claw/components/claw_capabilities/cap_max/` 已实现同一套协议 v2，
对上暴露 `max_cli` 能力与 `max` 控制台命令。

```
max status                              链路/心跳/LED/按键/审批状态（JSON）
max ping                                立即发一帧 nano_ping
max led 0|1|2 on|off                    红/蓝/绿
max approval TTL_S TEXT...              请求人手确认，返回 id 与 state=pending
max await MS                            等待结果：approved / denied / timeout
max help
```

- 串口（COM3）直接打 `max status` 就能看链路是否通；
- `link=false` 时的 `hint` 会提示查 JH3 针脚和 MAX 供电；
- 带空格的 `command_line` 只能由 LLM/HTTP 侧发起（console 的 `esp_console_split_argv` 会拆空格）。

接线完成后第一次联调：

```powershell
# 1) Nano 串口
.\scripts\serial-console.ps1 -Port COM3 -Send 'max status' -Seconds 4      # 期望 link=true
# 2) 点灯
.\scripts\serial-console.ps1 -Port COM3 -Send 'max led 2 on' -Seconds 3    # 绿灯
# 3) 审批：15 秒内按 SW1 短按 = 批准，按住 1.2 s 以上 = 拒绝
.\scripts\serial-console.ps1 -Port COM3 -Send 'max approval 15 close the door' -Seconds 3
.\scripts\serial-console.ps1 -Port COM3 -Send 'max await 20000' -Seconds 22
```

细节文档：`docs/devlog/2026-12-01-cap-max-nano-side.md`。

## 代码结构

- `main.c` — 初始化、心跳、帧解析状态机、按键读取、LED 控制
- `project.mk` — 工程配置（`TARGET := MAX32665`、`BOARD := FTHR`、`MAXIM_PATH`）
- `Makefile` — MSDK 的核心 Makefile 副本，不要改

## 已完成 / 下一步

- [x] M1 RGB 三色轮转 + 按键读取 + printf
- [x] M2 UART0 心跳帧 + `led_set` 命令
- [x] M3 审批流：`approval_req` / `approval_resp`，短按批准 / 长按拒绝 / 超时
- [x] M4 看门狗：3 s 收不到 Nano 帧 → 红灯闪，恢复自动回绿
- [x] Nano 侧 `cap_max` 与协议 v2 两端对齐（2026-12-01，Nano 实机验证 `link_down` 保护）
- [ ] 物理解线后的真实按键验证（现在用控制台 `y`/`n` 模拟）
- [ ] microSD 审计落盘
