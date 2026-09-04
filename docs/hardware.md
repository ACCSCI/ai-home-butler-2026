# 硬件方案

## 物料确认

| 订购型号 | 准确产品 | 数量 | 资料状态 |
| --- | --- | ---: | --- |
| MAX32666FTHR# | Analog Devices MAX32666FTHR Application Platform | 1 | 官方板卡手册已核对 |
| ABX00083 | Arduino Nano ESP32 with headers | 1 | 官方数据手册已核对 |

ABX00083 是 **Nano ESP32**，不是 Nano Matter。其无线与开发栈应按 ESP32-S3/Arduino ESP32 设计。

2026-09-04 的本地开箱照片确认两块板均已到货。MAX32666FTHR 套件还包含 MAX32625PICO 调试器、排线、Micro-USB 线和排针；Nano ESP32 已焊接排针。照片中未见明显板面损伤，电气状态仍须通过点亮测试确认。

## MAX32666FTHR

官方资料确认的关键能力：

- 双 Arm Cortex-M4F，最高 96 MHz；
- 1 MB Flash、560 KB SRAM、3 × 16 KB Cache；
- Bluetooth 5 Low Energy；
- 3 路 QSPI、3 路 I2C、3 路 UART、SD/SDIO、USB 2.0；
- 48 个 GPIO、8 输入 10 位 ADC；
- 板载 microSD、BMI160 六轴加速度计/陀螺仪、RGB LED、用户按键；
- 板载 MAX1555 单节锂电池充电器；
- 套件提供 MAX32625PICO SWD/MAXDAP 调试器，支持拖放烧录、SWD 调试和虚拟串口。

项目中的计划职责：

- 运行确定性授权与故障状态机；
- 控制 RGB LED，显示离线、正常、告警、待确认和执行中状态；
- 使用用户按键提供 R2 操作的实体确认；
- 维护网关心跳、看门狗和最小审计摘要；
- 可选：将离线审计或故障快照写入 microSD；
- 可选：通过 BLE 广播只读健康状态或辅助本地配网。

开发基线采用 ADI MSDK。官方 MSDK 的命令行构建映射中，MAX32666FTHR 使用 `TARGET=MAX32665`、`BOARD=FTHR`；这是工具链家族命名约定，不能自行改成未经支持的目标名。

## Arduino Nano ESP32（ABX00083）

官方资料确认的关键能力：

- u-blox NORA-W106-10B 模块，内部为 ESP32-S3；
- 双核 32 位 Xtensa LX7，最高 240 MHz；
- 2.4 GHz Wi-Fi 和 Bluetooth LE 5.0；
- 8 MB PSRAM、16 MB 外部 Flash；
- USB-C 供电、编程和串行通信；
- 板载 RGB LED；
- 默认 UART 引脚为 D1/TX、D0/RX；
- 工作电压和全部数字/模拟 I/O 均为 3.3 V，不耐受更高电压；
- 支持 Arduino ESP32 Board Package、Arduino Cloud 和 MicroPython。

项目中的计划职责：

- 连接家庭 Wi-Fi，并主动建立到云端的 TLS 会话；
- 处理消息重连、去重、超时和有限离线缓存；
- 通过 UART 与 MAX32666FTHR 交换命令和状态；
- 通过局域网 HTTPS/MQTT 调用本地连接器；
- 维护网络侧设备身份，不保存 NAS/路由器的管理凭据。

## 首版板间连接

优先采用 UART，原因是接线少、驱动成熟、日志可观察，足以覆盖 MVP 带宽。

| Nano ESP32 | MAX32666FTHR JH3 | 作用 |
| --- | --- | --- |
| D1 / TX | Pin 3, P0_10 / UART0 RX | Nano → MAX 数据 |
| D0 / RX | Pin 2, P0_9 / UART0 TX | MAX → Nano 数据 |
| GND | Pin 1 或 Pin 13, GND | 共地 |

首轮上电时两块板分别通过各自 USB 供电，只连接 TX、RX 和 GND。确认共地、电平和无反向供电后，再评估共用电源方案。UART 参数、CRC、帧长和重传策略需在到货实测后写入协议文档。

## 供电与接线注意

- Nano ESP32 I/O 只能使用 3.3 V；不得向其 GPIO 输入 5 V。
- MAX32666FTHR 的 VBUS 可在 USB 连接时提供 5 V，但板卡手册明确提醒：把 VBUS 用作输入时不得同时连接 USB，因为没有防止电流回灌 USB 的电路。
- 开发阶段不把两块板的 3.3 V 输出互连，也不从 GPIO 给对方供电。
- RX/TX 必须交叉连接并共地；接线后先用低速回环/心跳验证，再提高波特率。
- Nano ESP32 同时存在 Arduino 引脚号与 ESP32 GPIO 号；代码统一使用 `D0`、`D1` 等板卡标签，避免引脚编号模式差异。

## 到货点亮清单

- [x] 已拍摄包装、套件附件和开发板照片，原片位于本地 `Photos/outofbox/`；
- [ ] 补拍 MAX32666FTHR 裸板正反面与两块板同框照片；
- [ ] 近距离检查排针、USB 接口、按键、LED、microSD 卡座和焊点；
- [ ] 单板 USB 上电，记录枚举设备、串口和默认固件现象；
- [ ] MAX32666：安装 MSDK，编译并烧录 Hello World、LED、按键和 UART 示例；
- [ ] Nano ESP32：安装 Arduino ESP32 板包，运行 Blink、Wi-Fi Scan 和 UART 回环；
- [ ] 万用表确认 GND 连通和 UART 空闲电平；
- [ ] 两板 UART 心跳连续运行，记录错误率和重连表现；
- [ ] 记录 SDK/板包版本、接线照片和日志，写入首篇进度帖。

## 官方资料

- [MAX32666 产品页](https://www.analog.com/en/products/MAX32666.html)
- [MAX32666FTHR 板卡手册](https://www.analog.com/media/en/technical-documentation/data-sheets/max32666fthr.pdf)
- [ADI MSDK 用户指南](https://analogdevicesinc.github.io/msdk/USERGUIDE/)
- [ADI MSDK 源码](https://github.com/analogdevicesinc/msdk)
- [Arduino Nano ESP32 产品页](https://docs.arduino.cc/hardware/nano-esp32)
- [ABX00083 数据手册](https://docs.arduino.cc/resources/datasheets/ABX00083-datasheet.pdf)
- [ABX00083 完整引脚图](https://docs.arduino.cc/resources/pinouts/ABX00083-full-pinout.pdf)
- [Nano ESP32 引脚编号说明](https://support.arduino.cc/hc/en-us/articles/10483225565980-Select-pin-numbering-for-Nano-ESP32-in-Arduino-IDE)
