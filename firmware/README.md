# 固件工作区

最新访问方式为 `https://192.168.10.108/`，HTTP 80 已关闭，需设备证书和所有者登录。管理面加固及防自动擦除说明见 [安全加固验收](../docs/devlog/2026-09-12-security-hardening.md)；下文早期 HTTP 地址仅保留为历史记录。

2026-09-12 最新基线：应用 `0x2a7530` 字节，5 MiB 分区剩余 47%；已增加网络恢复、`sshctl`/`sshctl_admin`、`lan` 原生发现并验证长期记忆。旧版 SSH 工具已从 Agent 隐藏，改用受控 CLI。具体实测与限制以 [四阶段验收](../docs/devlog/2026-09-12-four-stage-acceptance.md) 为准，以下较早记录保留开发过程。

`esp-claw/` 使用 Git submodule 固定上游版本；本项目的板级配置在 `boards/` 中独立跟踪。

先运行 `scripts/prepare-firmware.ps1` 将 Nano 板级配置复制到上游构建目录。
然后在 ESP-IDF 5.5.4 环境中，从 `esp-claw/application/edge_agent` 运行：

```powershell
idf.py bmgr -c ./boards -b arduino_nano_esp32
idf.py build
```

编译前还需在 `components/http_server/frontend_source` 安装锁定依赖并生成板载网页：

```powershell
pnpm --ignore-workspace install --frozen-lockfile
pnpm --ignore-workspace run build
pnpm --ignore-workspace run typecheck
```

本机 pnpm 需要 `--ignore-workspace` 绕过上游仅包含 allowBuilds 的 workspace 文件。Python 使用 UTF-8，避免 Board Manager 的 Unicode 日志在 Windows GBK 下报错；激活脚本为 `scripts/idf-shell.ps1`。

本机从仓库根目录运行 `. ./scripts/idf-shell.ps1 -BuildOnly` 可只装载 S3 编译所需路径，不必等待 RISC-V 编译器和调试工具。上述路径属于本机工具链布局，换电脑需要重新安装并调整。

首个配置保留完整 edge_agent，硬件外设为空；不照搬 DevKitC 的 GPIO38 WS2812 驱动。后续再接离散 RGB LED 和 MAX32666 UART。

2026-09-10：完整 `idf.py build` 已通过（2415 个构建步骤），应用大小 `0x28cfe0` 字节，5MiB 应用分区剩余 49%。Flash 镜像和偏移由 `esp-claw/application/edge_agent/build/flash_args` 生成。

已使用 esptool 5.3.1 的 stub v1 烧录 `flash_args` 所列六个镜像，各镜像写后摘要校验均通过。启动日志确认 240MHz 双核、8MB PSRAM（80MHz）、根 Agent、调度器以及 19 组共 73 个能力注册完成；11 组能力对 LLM 可见。

本机板子的配网热点为 `esp-claw-32F1A1`，首次启动无密码，Web 入口为 `http://192.168.4.1/`。2026-09-12 家庭 Wi-Fi 已连接，当前 LAN Web 为 `http://192.168.10.108/`；MiniMax-M3 已完成板端多轮工具调用验证。设置完成后应为 AP 设置密码或关闭配网热点，避免开放配置入口。配置和凭据当前仍是开发环境存储，不能视为生产安全方案。

手机已确认可打开 Web 页面。新增 Wi-Fi 扫描选择功能已编译并以应用镜像单独更新到板子，实机扫描返回 19 个热点；手机端扫描选择反馈待确认。见 [验证记录](../docs/devlog/2026-09-10-wifi-picker.md)。

硬件已读出 ESP32-S3、16MB Flash、8MB PSRAM；启动与短时 SSH 调用已实测，长期稳定性尚待验证。2026-09-12 新增板载 `cap_ssh`，四项只读巡检、错误密钥拦截和超时返回均通过，见 [SSH 原型记录](../docs/devlog/2026-09-12-ssh-prototype.md)。随后新增默认禁用、通过本地配置启用的 `ssh_exec`，实测模型自主远程查询和板端 Lua 写入/运行，见 [MiniMax Agent 验证](../docs/devlog/2026-09-12-minimax-agent-validation.md)。最新应用大小 `0x29d5c0` 字节，5MiB 应用分区剩余 48%，已单独更新应用镜像，保留数据与配置。原固件读取文件保存在主仓库忽略的 `private/backups/`，可能包含设备配置，不应发布。

烧录前的完整备份 `private/backups/nano-original-packet512-16mb.bin` 已生成（16,777,216 字节），并用独立连接、旧版 RAM 下载助手执行 `verify-flash`，当时设备端整片摘要与本地文件一致。尚未执行恢复测试。

默认 esptool 5.3.1 stub v2 的 4096 字节读取包在本机中断；`scripts/read-nano-packets.py` 使用 512 字节包、窗口 1 完成整片备份。不要把读取规避参数直接当作写入参数。测试证据见 [USB 读取诊断](../docs/devlog/2026-09-10-usb-read-diagnosis.md)。
