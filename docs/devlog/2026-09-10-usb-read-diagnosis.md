# Nano ESP32 Flash 读取诊断

目标：在不擦除、不写入 Flash 的条件下，定位完整备份失败原因并取得可校验备份。

## 对照条件

- Arduino Nano ESP32 with headers，ABX00083；实测 ESP32-S3、16MiB Flash、8MiB PSRAM。
- Windows 原生 USB Serial/JTAG。Arduino 运行模式为 COM4，ROM 下载模式为 COM3；端口号属于本机枚举结果，不应写死为通用规则。
- esptool 5.3.1 默认使用 stub v2；`--stub-version 1` 用于旧版 RAM 下载助手对照。RAM 助手不替换 Flash 中的应用固件。
- 本轮没有烧录、擦除、修改 eFuse 或修改系统驱动。

## 已完成测试

| 方法 | 区域 / 长度 | 结果 |
| --- | --- | --- |
| 默认 stub v2 | 0 / 64KiB、256KiB | 成功 |
| 默认 stub v2 | 0 / 1MiB、16MiB | 串口数据中断 |
| 独立连接、默认 stub v2 | 0x50000 / 64KiB，两次 | 均失败 |
| ROM，无 stub | 0x50000 / 64KiB | 成功，53.3 秒 |
| stub v1 | 0x50000 / 64KiB | 成功，5.9 秒；SHA256 与 ROM 相同 |
| stub v1 | 0 / 1MiB | 成功，91.6 秒 |
| stub v2，512 字节包、窗口 1 | 0 / 1MiB | 成功，约 9.5 秒；SHA256 与 v1 相同 |
| stub v2，512 字节包、窗口 1 | 0 / 16MiB | 成功，138.1 秒；传输 MD5 通过 |
| stub v1，独立连接校验 | 0 / 16MiB | `verify-flash` 成功，设备端摘要与完整备份一致 |
| stub v2，4096 字节包、窗口 1 | 0 / 1MiB | 两次停在已读约 320KiB 之后；显式超时复测报数据包传输中断 |
| stub v2，512 字节包、窗口 64 | 0 / 1MiB | 成功，约 9.5 秒；SHA256 与 v1 相同 |

当前证据指向 stub v2 的大数据包读取与本机 USB 路径的兼容性问题；4096 字节包即使把窗口降到 1 仍失败，而相同窗口的 512 字节包完成整片读取。512 字节包将窗口恢复到 64 仍可读完 1MiB，进一步说明包大小是此次关键变量，而不只是窗口大小。不能据此把底层机制归因到某一条驱动代码或上游缺陷。仅缩小读取总长度、每块重连不足以可靠规避。

## 可重复工具

`scripts/read-nano-packets.py` 仅执行读取，校验设备返回的 MD5，成功后才保存文件，并输出 SHA256；拒绝覆盖已有文件。运行环境需要 esptool 5.x。参数 `--packet 512 --window 1` 为当前测试组合。

`scripts/backup-nano-isolated.py` 记录独立分块测试和失败日志；此前产生的部分文件不是完整备份，不可用于整片恢复。

## 官方恢复路径

Arduino 官方板卡包及 IDE 可恢复 Arduino bootloader 和普通 sketch 上传功能，但不能恢复用户原有配置和数据。恢复流程中的擦除会丢失数据，不能把官网恢复流程当作逐字节原始备份。

- [Arduino Nano ESP32 官方恢复教程](https://support.arduino.cc/hc/en-us/articles/9810414060188-Reset-the-Arduino-bootloader-on-the-Nano-ESP32)
- [Espressif 新下载助手说明](https://github.com/espressif/esp-flasher-stub)
- [上游 USB 传输相关讨论，仅作为线索](https://github.com/espressif/esp-flasher-stub/issues/33)

## 整片校验状态

完整备份为 `private/backups/nano-original-packet512-16mb.bin`，长度 16,777,216 字节。

SHA256：`6113c4beeea3f7b9ae94e513c90b47f7790904759ca53fb2299d5dccc467c462`。

取得文件后用 stub v1 独立执行 `verify-flash 0 <备份文件>`，结果为 `Verification successful (digest matched)`。这证明整片备份与设备 Flash 内容匹配，但不等于已实际验证恢复写入。

完整备份和含设备数据的日志仅保留在 Git 忽略的 `private/` 下，不发布。此前分块失败留下的文件只作为诊断证据，不作为恢复镜像。根因定位测试结束前后均未写入 Flash。
