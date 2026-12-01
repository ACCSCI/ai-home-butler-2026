# 物料清单（BOM）

面向比赛提交帖的“完整物料清单”。只列公开可查的型号与用途，不含订单号、价格明细、收件信息。

## 核心板卡

| # | 物料 | 型号 / 规格 | 数量 | 在作品中的作用 |
| --- | --- | --- | ---: | --- |
| 1 | MAX32666FTHR# 开发板 | ADI/Maxim MAX32666FTHR，Cortex-M4F 96 MHz，1 MB Flash / 560 KB SRAM | 1 | **必选 ADI 物料**。硬件协处理器：RGB 状态灯、实体审批按键、心跳与看门狗；以后加 microSD 审计 |
| 2 | Arduino Nano ESP32 with headers | ABX00083，ESP32-S3，8 MB Flash / 512 KB SRAM + 2 MB PSRAM，板载 USB-C | 1 | 主控：跑完整 ESP-Claw `edge_agent`（HTTPS 管理面、Agent、LAN 发现、长期记忆、BLE、出站 WSS 中继） |
| 3 | MAX32625PICO 调试器 | MAX32666FTHR 套件附带，CMSIS-DAP + CDC | 1 | SWD 烧录 MAX 固件；把 MAX 的控制台 UART1 桥成 PC 上的 COM 口。随套件提供，非单独采购 |

## 连接与供电

| # | 物料 | 型号 / 规格 | 数量 | 用途 |
| --- | --- | --- | ---: | --- |
| 4 | USB-C 数据线 | USB 2.0，支持数据（非纯充电线） | 1 | Nano ESP32 供电 + USB Serial/JTAG 控制台 + 烧录 |
| 5 | Micro-USB 数据线 | USB 2.0 | 2 | 一条给 MAX32666FTHR 供电；一条给 MAX32625PICO（调试器） |
| 6 | 杜邦线（母-母） | 2.54 mm，10 cm 左右 | 3 | Nano `D1`→MAX `P0_10`、Nano `D0`←MAX `P0_9`、`GND`↔`GND` |
| 7 | 排针 | 2.54 mm 单排 | 1 段（3 针） | MAX32666FTHR 的 JH3 只有孔，需要焊 3 针才能插杜邦线；Nano 侧排针已焊好 |
| 8 | USB 电源 | 5 V/1 A 以上，含两个 USB-A 口 | 1 | 给两块板稳定供电（也可直接用电脑的两个 USB 口） |

## 软件与云资源（无实物）

| # | 项目 | 说明 | 费用 |
| --- | --- | --- | --- |
| 9 | ESP-IDF | v5.5.4（`D:\EEworld\tmp\idf554`），构建 `edge_agent` | 免费 |
| 10 | Analog Devices MSDK | `vendor/msdk`（gitignore，不入库），构建 MAX 固件 | 免费 |
| 11 | Arm GNU Toolchain | 14.2.Rel1（`arm-none-eabi-gcc`） | 免费 |
| 12 | pyocd + Maxim CMSIS-Pack | `pyocd pack install MAX32665`，烧录 MAX 固件 | 免费 |
| 13 | Cloudflare Workers / Durable Objects / D1 / Email | 公网中继 `relay.accsci.top`：WSS 长连接、边缘前端、邮箱验证码登录 | 免费额度内；付费计划约 $5/月起（本作品用免费额度 + 少量 DO 请求） |
| 14 | 云端大模型 API | OpenAI 兼容接口，当前 `deepseek-v4.1-flash` | 按量计费 |

## 未使用/不需要的物料

- 不需要 SD 卡：泰山派那类 SBC 未参与最终方案，Nano 的存储走板载 FATFS 分区；
- 不需要额外电平转换：Nano 与 MAX 都是 3.3 V 逻辑；
- 不需要焊接 MAX32666FTHR 的其它排针：只用到 JH3 的 3 个针脚（GND / P0_9 / P0_10）。

## 接线要点

```
Nano D1 (GPIO43, TX) ──► MAX JH3 Pin3 P0_10 (UART0 RX)
Nano D0 (GPIO44, RX) ◄── MAX JH3 Pin2 P0_9  (UART0 TX)
Nano GND             ───  MAX JH3 Pin1 / Pin13 GND
```

- 两块板各用各的 USB 供电，**3V3 不互连**（各自有稳压器，互连会倒灌）。
- 115200 8N1，无流控。
- 接线图：`docs/assets/wiring-max32666.png`。
