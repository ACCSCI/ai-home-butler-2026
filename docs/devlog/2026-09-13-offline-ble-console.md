# 2026-09-13：离线 PWA 与 Nano 蓝牙管理

## 重做：回到原版 Claw UI

用户指出首版是独立精简页面，不符合“同一套 Claw UI”的要求。本次撤掉其 HTML/app.js/style.css，以原版 `http_server/frontend_source` 的 SolidJS 页面为唯一前端；`web/ble-console` 改为协议库及部署打包目录。保留原版侧栏、配色、页面和 Wi-Fi 接口，新增连接入口及 BLE API 适配。板载 `/` 与 Workers 的 HTML 相同，不复制设计或另做页面；原 `/ble/` 跳转到 `/`。

- BLE 页面支持：状态、STA 扫描配网、SSH 主机／凭据／审批／Full Auto、原版文字聊天；其余页面及文件／附件、AP／时区、重启明确要求 Wi-Fi。LAN 发现缓存文件按钮在 BLE 下禁用，仍可通过聊天让 Agent 扫描。
- 连接切换会清除页面设备缓存、使排队操作失效；管理写操作不会自动重发。Wi-Fi 配置读出只含秘密存在标志，密码不回显；同名 SSID 空白密码保留，新 SSID 不继承旧密码。
- 原版 Markdown 库沿用固定版本和 SRI 校验，打包为板载／PWA 静态资源，无外部运行时 CDN 依赖。Cloudflare CSP 使用实际内联脚本 SHA-256 白名单，不启用 `unsafe-eval` 或任意内联脚本。
- 修复原版哈希路由离线失效：Service Worker 将 `#status` / `#webim` 等片段移除后才匹配静态白名单，不忽略查询参数、不缓存 API、文件或秘密。内容哈希自动驱动缓存版本；更新等待旧页面关闭，不中途强制刷新。
- 前端类型检查、构建、5 组协议／缓存自动测试通过。浏览器加密 GATT **模拟**测试通过原版 Full Auto 开关、Wi-Fi 扫描、文字收发与离线 Markdown，390px 无横向溢出；模拟不算真实安卓或硬件验收。
- Workers 版本 `32150773-39be-4338-a97e-fdacc11b3f68` 已发布。7 个静态资源与构建产物逐字节一致、脚本 CSP 哈希正确、私有路径及 API 不公开、POST 不代理。公网浏览器阻断所有请求后原版 `#status` 刷新成功，未缓存请求确认失败。见 `tmp/claw-ui-redo-public-test.log`、`tmp/claw-ui-redo-public.png`。
- 中英文文档行对齐通过，文档站 88 页构建通过。真实安卓首次安装／离线 BLE 连接仍需用户手机验收。
- 最终固件 3,018,192 bytes，SHA-256 `e8b079dc64abaa13faa94c5c5259fefb47f76a87a0c6b72ff3ad62951ce6d552`；仅写 `0x20000` 并校验成功。构建仍报告已有 ROM ELF 环境缺失及可选 Kconfig 符号告警，但返回成功并通过实机回归；见 `tmp/claw-ui-redo-build-final.log`、`tmp/claw-ui-redo-flash.log`。
- 升级前应用备份 `private/backups/nano-pre-claw-ui-redo-app-20260913.bin`（SHA-256 `12c9bcced6260dc5ab6ec71263697fe477fb90fc7bdc65e73fc9f6946c812d29`）；NVS 备份 `private/backups/nano-pre-claw-ui-redo-nvs-20260913.bin`（SHA-256 `f9ea6a2f3d5ba84955afecdac27318a50a5125385cafe0e41eb4e6f24613d640`）。未擦除 NVS／数据／分区表或烧 eFuse。
- 板载 7 个资源与原版前端／Workers 逐字节一致，旧 `/ble/` 跳转通过。真实 BLE 通过配置密码脱敏、扫描 11 个 AP、原 2 主机／1 凭据、Full Auto 开关与恢复、固定指纹 SSH `hostname → minishark`、Agent 回传，以及错误密钥／篡改／重放拒绝。见 `tmp/claw-ui-redo-assets-test.log`、`tmp/claw-ui-redo-ble-test.log` 和忽略目录中的 `private/claw-ui-redo-ble-acceptance.json`。
- Wi-Fi 安全回归通过：16 路由拒绝未认证请求，HTTPS 校验、CSRF、跨源拒绝、密码空白保留／明确清除、WebSocket 升级前认证、STA 成功后关闭 AP。见 `tmp/claw-ui-redo-web-security.log`。没有增加云端命令代理或放松板端 Origin 检查。

以下是重做前首版的历史记录，不代表当前界面架构：

后续发布更新：用户授权使用 Wrangler 后，已部署至 https://nano-claw-console.nonesimple.workers.dev/ ，版本 `33227445-951c-42d7-b545-ca9b2d277d97`。使用当前唯一登录账户新建 Worker，没有覆盖已有服务。仅上传 9 个静态运行资源与静态 Worker，无家庭设备凭据。公网浏览器完成缓存后阻断全部网络，刷新和新开页面仍显示“离线就绪”，未缓存请求确认失败。下文“未部署”是发布前验收记录；公网发布步骤现已完成，真实安卓手机验收仍待完成。

## 已实现

- 一份静态前端源码 `web/ble-console`，构建产物同时用于 Cloudflare Workers 静态资源与板载 `/ble/` gzip 副本。原 `/` Wi-Fi 完整控制台保留；新页面不是所有原页面的完整镜像。
- 首次可信 HTTPS 缓存，Service Worker 白名单缓存所有运行资源；缓存完整后才显示“离线就绪”。更新等待旧窗口关闭，不强制打断操作。手机无需与板子同网；近场 BLE 直接通信，Nano 独立联网执行 SSH／云端推理。
- 板端 `ble_owner` 独占 NimBLE；独立随机所有者密钥经 USB 导入，未配置时不广播。HKDF-SHA256 + 双向 AES-256-GCM、逐连接随机盐与单调序号；错误密钥、篡改、重放断开。
- Wi-Fi 扫描／设置、主机／凭据管理、全场景 Full Auto、审批／拒绝、只读巡检、文本 Agent 聊天复用现有逻辑。不会因断线自动重发写命令。
- 手机可选记住不可导出的 CryptoKey；不会把 SSH／Wi-Fi 秘密放入缓存。完整物理加密与前向保密未实现，协议未经独立安全审计，不应宣传为生产安全网关。

## 实机与浏览器证据

| 检查 | 结果／证据 |
| --- | --- |
| 固件构建、app-only 写入 | 通过；`tmp/ble-owner-build-final.log`、`tmp/ble-owner-flash-v3.log` |
| BLE 所有者认证、Wi-Fi 扫描 | 通过；CMCC 网络连接保持，扫描 11 个 AP；`private/ble-acceptance-2.json` |
| 共享主机／凭据 | 读取原 2 台主机、1 份凭据；不回显秘密 |
| Full Auto | 真实 BLE 切换通过，测试结束恢复 OFF |
| BLE → Nano → SSH | 固定指纹验证通过，Ubuntu `hostname` 返回 `minishark` |
| BLE → Agent → 工具 → BLE | 真实 MiniMax Agent 调用 `ssh_cli`，参数 `sshctl mode`；回复回到 `ble_owner`；`private/ble-final-agent-trace.log` |
| 错误密钥／篡改／重放 | 三项真实 BLE 连接测试均拒绝并断开 |
| PWA 离线加载 | 停止本地服务器后刷新／新开页面仍完整加载；未缓存 URL 网络请求失败 |
| 手机尺寸 UI | 390×844 无横向溢出；axe-core 0 违规；一键 Full Auto、审批、删除本机授权用明确标记的测试数据通过，不混同实机 BLE 测试 |
| 协议自动测试 | 4 组通过：Node 原生加密互通、非导出密钥、方向／会话区分、篡改、序号、分片长度／次序异常 |
| Workers | Wrangler 4.131.1 本地打包 dry-run 通过，未部署公网 |
| 9 个资源字节一致 | 最终板载 `/ble/`、Workers 本地服务与源码完全一致；板载未认证 401、未知资源 404；`tmp/ble-assets-acceptance.log` |
| Wi-Fi 安全回归 | 16 路由未认证拒绝、HTTPS 证书、CSRF、Origin、秘密不回显、空白保留、WebSocket 升级前认证、AP 关闭全部通过；`tmp/ble-web-security-regression.log` |
| 最终 v3 固件复测 | `private/ble-acceptance-v3.json`；认证、扫描、SSH 主机名及错误密钥／篡改／重放再次通过；模式没有开启 |
| 中英配套文档 | 行对齐 0 错误，站点 88 页构建通过 |

首次测试定位并修复了两个问题：小分片快照偏慢（读响应按 MTU 自适应、最多 128 字节）；蓝牙聊天缺少 Event Router outbound binding（新增 `ble → local_send_message`，与 Web 出口并存）。首次缺失聊天回传的测试没有被算作通过。

## 固件与恢复边界

- 最终 app：2,997,824 bytes；SHA-256 `12c9bcced6260dc5ab6ec71263697fe477fb90fc7bdc65e73fc9f6946c812d29`。
- 只写 `0x20000` 的应用；没有写 bootloader、分区表、SYSTEM、DATA，没有擦 NVS 或烧 eFuse。
- 升级前 app：`private/backups/nano-pre-ble-app-20260913.bin`，SHA-256 `8a49f11c7556ec3bccb55fdb402b5c17ea6f8baa6c97145f575da18483627f23`。
- 升级前 NVS：`private/backups/nano-pre-ble-nvs-20260913.bin`，24,576 bytes，SHA-256 `af30a9f4dde09a83b4389e9a2e65b3dc94b4ea44a44535297440dc57e808cb42`。
- 所有者密钥：`private/ble-owner.json`（仅本地，不打印、不提交）。`ble_owner set` 后必须重启才切换密钥；“忘记本机授权”不是全局吊销。

## 尚需完成的外部验收

1. 选择／授权 Cloudflare 账户后部署静态网页，确认实际手机网络可达性。Worker 只分发页面，不提供公网设备穿透，不存放家庭设备凭据。
2. 安卓 Chrome 首次加载 → 离线就绪 → 添加主屏幕 → 手机 Wi-Fi／移动数据关闭，蓝牙开启 → 重开页面并连接 Nano。桌面蓝牙实测和浏览器测试不能替代这一步。
3. 蓝牙新 Wi-Fi 凭据切换及长时间射频共存需要真实手机场景验收；本轮已验证扫描，未更改现有家庭 Wi-Fi。

普通局域网 HTTP IP 可以打开普通页面，但不满足 Service Worker／Web Bluetooth 的安全上下文。当前自签名 HTTPS 告警点继续不能保证离线安装；必须让浏览器真正信任有效证书（含 IP SAN），或从 Workers 的可信 HTTPS 地址首次缓存。不同网址的 PWA 缓存／记住授权彼此隔离。

使用与构建入口：`web/ble-console/README.md`。不运行完整 `idf.py flash`，它会包含不应覆盖的数据镜像。
