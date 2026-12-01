# Nano 板载 SSH 原型

目标：ESP-Claw Agent 运行在 Nano 上，SSH 命令在目标设备执行；不增加 Agent 主机。

## 实现

- 新增 `cap_ssh` / `ssh_inspect`，通过原有 capability 注册表提供给 Agent；不修改核心调度循环。
- 首轮仅允许 `system` / `uptime` / `disk` / `hostname`，对应 `uname -a` / `uptime` / `df -h` / `hostname`。
- 一个 USB 配置的测试目标；IPv4、密码认证、ECDSA P-256 主机密钥。
- 认证前校验 SHA-256 主机密钥指纹。首次由本机 SSH 取得并固定，属于 TOFU，不等于独立身份核验。
- 非阻塞网络 I/O、15 秒操作截止时间、有限输出与截断标记、串行互斥；异常路径回收连接。
- `ssh_probe IP` 仅握手、不发送凭据；`ssh_test operation` 通过 capability 注册表执行；`ssh_forget` 移除 NVS 配置。
- `scripts/ssh-board-test.py` 从 Git 忽略的 `private/ssh-test-target.json` 读取用户提供的配置，不在终端打印密码或配置命令回显。

## 边界

凭据文件是用户要求保存的本机明文文件，已用 `git check-ignore` 确认不进入 Git。板上测试凭据保存于未加密 NVS，USB 配置采用 Base64 仅为避免转义，不是加密。请勿录制配置串口；不得将该原型当作生产凭据保险库。

依赖是用户指定项目中的 ESP-IDF/mbedTLS libssh2 移植版，标识 `1.10.1_DEV`，来源提交和许可证见 `components/common/ssh2_port/PROVENANCE.md`。生产化之前需要升级并审计依赖，不能通过降低服务器算法策略来迁就旧客户端。

当前没有任意 Shell、交互终端、密钥登录、多设备凭据管理或公网入口。模型 API 尚未配置，工具注册成功不等于自然语言端到端验证成功。LAN 自动发现仍是后续任务。

## 初始验证

- 电脑端已成功 SSH 认证并执行 `uname -s`，返回 Linux、退出码 0。
- 用户给出的 Wi-Fi 简称与实际扫描 SSID 有差异，使用对应的实际 SSID 后 Nano 成功联网。
- ESP-IDF 5.5.4 / Nano 编译成功；应用 `0x29d040` 字节，5 MiB 应用分区剩余 48%；仅刷应用，写后摘要校验通过，NVS 和数据分区保留。
- 根 Agent 启动正常，SSH 能力注册，12 个能力组对 LLM 可见。
- 第一次板端握手失败，尚未发送凭据。诊断返回 `Failed sending banner`：新增的非阻塞连接代码在 select 超时后以 getpeername 判定连接完成，但 lwIP 在 TCP 尚处于 SYN_SENT 时也可能返回远端地址。改为只接受 socket 可写事件且 SO_ERROR=0 后，握手与认证成功；未修改 Ubuntu 安全策略。
- 中英文文档对齐检查 0 错误、0 警告，文档构建 88 页成功。

## 板端实测结果

- Nano 地址 `192.168.10.108`，目标 Ubuntu `192.168.10.107:22`。
- Nano 和电脑独立握手得到的 ECDSA P-256 主机密钥指纹一致。
- 系统、运行时间、磁盘、主机名四项成功，退出码均为 0；主机名 `minishark`，根分区 468G、使用率 12%（测试时快照）。中文输出保存在 UTF-8 JSON 中。
- 临时下发错误指纹，板子在 host_key_verify 阶段拒绝，未认证、未执行命令；测试后恢复正确配置。
- `reboot` 作为不支持的 operation 被本地拒绝，没有向 Ubuntu 发送重启命令。
- 本机临时静默 TCP 服务作为超时夹具，板子在握手阶段 15.06 秒返回 ESP_ERR_TIMEOUT；随后恢复真实目标，hostname 再次成功。夹具已关闭，不修改 Ubuntu 服务或防火墙。
- 连续 10 次 hostname 均成功，每次约 1.47–2.53 秒；内部空闲内存前后均 221143 字节。总空闲堆短测下降 4432 字节，尚未据此判定泄漏或通过长期稳定性测试。
- Web 在测试后仍返回 HTTP 200。
- 最后一版仅修正成功结果中的 libssh2 历史 EAGAIN 显示：成功时 ssh_error=0。运行库可能保留旧错误码，不能把它当作本次调用失败。
- 最终应用大小 `0x29d0f0`（2740464 字节），应用单独刷写及摘要校验成功。重启后未重新下发凭据，SSH system 仍成功，ssh_error=0、exit_code=0；Wi-Fi 仍已连接，LAN Web 返回 HTTP 200。证明此次更新保留了 Wi-Fi 和 SSH 测试配置。

## 本机复用

在项目根目录使用 `tmp/idf554-python/Scripts/python.exe scripts/ssh-board-test.py ACTION`：

- `wifi`：保存并应用私密文件内的 Wi-Fi 配置。
- `pc-check`：本机独立验证目标和已保存指纹，执行 uname -s。
- `probe`：Nano 仅执行 SSH 握手。
- `provision`：通过 USB 下发私密文件中的目标和已固定指纹。
- `inspect --operation system|uptime|disk|hostname`：板端只读巡检。
- `guards` / `timeout` / `repeat`：保护与重复调用测试；前两者临时更换板上测试配置并在 finally 中恢复。

该脚本依赖 pyserial 与 paramiko（本机测试版本 5.0.0），默认 COM3。换电脑或重新枚举串口后用 `--port` 指定，不要把凭据写进命令行参数或提交到 Git。
