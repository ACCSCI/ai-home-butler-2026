# Nano 侧 MAX32666 链路：`cap_max`（2026-12-01）

目标：把 MAX32666FTHR 从“能点灯”推进到“Nano 可以查询、可以命令、可以把高风险操作交给它审批”。
本文记录 Nano ESP32 侧的实现与验证。MAX 侧固件见 [2026-11-30-max32666-bringup](2026-11-30-max32666-bringup.md) 与 `firmware/max32666/`。

## 1. 接线（尚未完成）

| 信号 | Nano ESP32 | MAX32666FTHR JH3 |
| --- | --- | --- |
| Nano TX → MAX RX | D1（GPIO43） | Pin 3 · P0_10 · UART0 RX |
| Nano RX ← MAX TX | D0（GPIO44） | Pin 2 · P0_9 · UART0 TX |
| 地 | GND | Pin 1 / Pin 13 |
| 3V3 | **不连** | **不连** |

两块板各用各的 USB 供电，3.3 V 永不互连。115200 8N1，无流控。
接线图：`docs/assets/wiring-max32666.png`（源文件 `wiring-max32666.html`）。

## 2. 为什么用 UART1

Nano 的控制台走 USB Serial/JTAG（`CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y`、`CONFIG_ESP_CONSOLE_UART_NUM=-1`），
UART0 与 UART1 都空着。选 UART1 是因为 `D1/D0` 正好是 GPIO43/44，和官方 Arduino Nano ESP32 的
串口标注一致，用户照着板子丝印就能接；UART0 保留给未来的 JTAG/调试用途。

## 3. 协议 v2

```
帧 = A5 5A | type(1) | len(1) | payload(len) | crc16(2, CCITT-FALSE, 覆盖 type..payload)
CRC 多项式 0x1021，初值 0xFFFF，小端追加
```

| type | 方向 | payload | 说明 |
| --- | --- | --- | --- |
| `0x01` heartbeat | MAX→Nano | `uptime_ms(4) leds(1) btn(1) flags(1)` | 1 Hz；bit0 链路正常，bit1 有审批，bit2 按键按住 |
| `0x02` nano_ping | Nano→MAX | `seq(1)` | 1 Hz 心跳；MAX 无回应超过 3.5 s 判定链路断 |
| `0x03` nano_pong | MAX→Nano | `seq(1)` | 回显 |
| `0x10` approval_req | Nano→MAX | `id(1) ttl_s(1) text_len(1) text(≤32)` | 请求人手确认 |
| `0x11` approval_resp | MAX→Nano | `id(1) result(1) waited_ms(2)` | 0=超时 1=批准 2=拒绝 3=忙 |
| `0x20` led_set | Nano→MAX | `color(1) on(1)` | 0=红 1=蓝 2=绿 |
| `0x21` led_ack | MAX→Nano | `ok(1)` | 命令回执 |

MAX 侧显示状态机：未见过 Nano 时三色轮转（吸引态），链路正常绿灯常亮，等待审批蓝灯 250 ms 闪，
刚批准绿+蓝、刚拒绝/超时红灯 0.6 s，链路丢失红灯闪。
按键：短按（<1.2 s）批准，长按拒绝；TTL 到期回 timeout。

## 4. 实现位置

- `firmware/esp-claw/components/claw_capabilities/cap_max/`
  - `CMakeLists.txt`：`idf_component_register(SRCS "src/cap_max.c" INCLUDE_DIRS "include" REQUIRES claw_cap claw_core driver esp_timer console)`
  - `include/cap_max.h`：`esp_err_t cap_max_register_group(void);`
  - `src/cap_max.c`：UART 驱动、帧解析状态机、心跳任务、`max` 控制台命令、`max_cli` 能力
- `firmware/esp-claw/components/common/app_claw/Kconfig`：`APP_CLAW_CAP_MAX`（default y）
- `firmware/esp-claw/components/common/app_claw/idf_component.yml`：按 `$CONFIG{APP_CLAW_CAP_MAX}` 引入 cap_max
- `firmware/esp-claw/components/common/app_claw/app_capabilities.c`：`app_cap_register_max` + 两处表项

组件必须同时改三处（Kconfig、idf_component.yml、app_capabilities.c），只加目录不会进构建；
`idf_component.yml` 里漏了 rules 会导致“组件没被依赖、被 component manager 清掉”的连锁错误。

## 5. 对外能力

JSON 入参：`{"command_line":"..."}`，命令与 CLI 一致：

```
max status                              链路、心跳、LED、按键、审批状态
max ping                                立刻发一帧 nano_ping
max led 0|1|2 on|off                    红/蓝/绿
max approval TTL_S TEXT...              请求人手确认（TTL 秒，文本 ≤32 字节）
max await MS                            阻塞等待审批结果（≤60000 ms）
max help
```

LLM 侧描述强调：这是本地硬件通道，不做网络访问，审批必须由人按键。
`max approval` 返回 `id` 与 `state=pending`；随后 `max await 20000` 返回
`{"ok":true,"id":N,"result":"approved|denied|timeout","waited_ms":449,"approved":true}`。
链路断开时命令返回 `{"ok":false,"error":"link_down"}`，并带排查提示（JH3 针脚 / MAX 供电）。

## 6. 验证（2026-12-01）

```
I (29412) cap_max: UART1 ready: TX=43 RX=44 @115200
I (29412) app_capabilities: Register MAX32666 link (LED + approval button) ok (groups=3, caps=3)
```

串口（COM3）实际输出：

```
app> max status
MAX {"ok":true,"link":false,"uart_ready":true,"max_uptime_ms":0,"leds":0,"btn":0,
     "flags":0,"rx_frames":0,"tx_frames":3,"approval":{...},
     "hint":"MAX32666 not answering: check JH3 pins (GND/P0_9/P0_10) and that
             the MAX board has its own USB power"}

app> max led 2 on
MAX {"ok":false,"error":"link_down"}

app> cap call max_cli {"command_line":"max"}
{"ok":true,"usage":"max status | max ping | ...","colors":"0=red 1=blue 2=green",...}
```

结论：UART1 初始化、每秒 ping（`tx_frames` 递增）、链路判定、`link_down` 保护、能力注册都正常。
`link=false` 是预期结果——JH3 排针还没焊，MAX 与 Nano 之间没有实线。

构建占用：`edge_agent.bin` 0x2e6630（3,042,352 字节），应用分区剩 42%。

## 7. 已知边界

- 桥接上限按“一次一个审批”设计：`max approval` 忙时直接返回 `approval_busy`，不做队列。
- 链路判定 3.5 s，MAX 侧 3 s 红灯；两者不完全相等是有意的，避免 Nano 重启瞬间两边同时抖。
- `cap call` 走 console 时 JSON 里的空格会被 `esp_console_split_argv` 拆开，带空格的
  `command_line` 只能由 LLM/HTTP 侧调用；串口自测请用无空格命令。

## 8. 下一步（需要焊接）

1. 焊 JH3 的 Pin 1/2/3（GND / P0_9 / P0_10），杜邦线接 Nano D0/D1/GND。
2. 上电后 `max status` 应变为 `link=true`，`max_uptime_ms` 开始增长。
3. `max led 2 on` 点绿灯；`max approval 15 test` 后按 MAX 的 PB0 短按/长按，观察
   `max await` 的 `approved`/`denied` 与 RGB 反馈。
4. 把审批接进 Agent：高风险工具调用前先 `max approval`，拿 `approved=false` 就中止。
