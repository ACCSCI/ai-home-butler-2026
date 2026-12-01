# AI 家庭设备管家

面向家庭 NAS、智能路由器、家庭服务器、Home Assistant 和摄像头等数字设备的边缘运维终端。Arduino Nano ESP32 运行完整 ESP-Claw `edge_agent`，在板上组织上下文、调用工具、保存记忆并提供 Web 界面；云端大模型提供推理。基础系统不需要常驻电脑。

> 2026-09-10 架构已调整，以 [系统架构](docs/architecture.md) 为准；早期项目定义、需求和决策文档仍有待同步，不能据此将 Agent 放回电脑或云端。

本项目已入围 **2026 DigiKey 得捷“创想生活”DIY 设计大赛**，两块开发板已到货。当前处于方案、工程初始化与硬件点亮阶段，计划在 **2026-12-13** 前完成参赛作品。

## 核心原则

- **本地凭据不出家庭网络**：NAS、路由器等设备的密钥仅由家庭侧连接器保存。
- **板上执行工具闭环**：Agent 通过参数化工具按实际网络环境发现设备，不写死扫描网段；工具校验参数、限制资源使用并记录结果。
- **所有者选择审批策略**：支持逐主机审批／巡检策略，也支持所有者一键开启 Full Auto；启用范围与服务器指纹校验仍有效。
- **断网仍然安全**：失联时停止接收远程指令，本地监测、看门狗和告警缓存继续工作。

## 参赛物料

| 物料 | 数量 | 计划角色 |
| --- | ---: | --- |
| MAX32666FTHR# | 1 | 边缘控制、本地状态与实体交互、看门狗和安全状态机 |
| Arduino Nano ESP32 with headers（ABX00083） | 1 | 完整 edge_agent、Web UI、局域网发现、自动化和云端推理调用 |
| MAX32625PICO（MAX32666FTHR 套件附带的调试器） | 1 | SWD 烧录与串口桥（CMSIS-DAP + CDC，非独立采购件） |

完整清单（含 USB 线、杜邦线、电源等）见 [物料清单](docs/bom.md)。

> ABX00083 的准确产品名称是 Arduino Nano ESP32 with headers，并非 Nano Matter。该信息已由订单和 Arduino 官方资料交叉确认。

## 系统概览

```mermaid
flowchart LR
    U[局域网手机浏览器] <--> N[Arduino Nano ESP32\n完整 edge_agent / Web]
    P[安卓离线 PWA] <-- 加密 BLE --> N
    S[Workers 静态页面] --> P
    R[公网手机浏览器] <-- HTTPS --> C[云端中继]
    N <-- 主动 WSS 连接 --> C
    N <-- HTTPS --> AI[云端大模型推理 API]
    N <-- UART 帧协议 --> M[MAX32666FTHR\n边缘控制器]
    N <-- 发现 / 协议工具 --> D[局域网设备]
    M --> H[按键 / LED / 看门狗]
```

正式系统框图（无 mermaid 渲染器时的替代，含五层结构与每条链路的协议标注）：
[系统框图 PNG](docs/assets/architecture-overview.png) · [矢量源文件](docs/assets/architecture-overview.html)。

公网中继已落地（2026-11-26）：Cloudflare Worker + Durable Object，自定义域名 <https://relay.accsci.top>，
出站 WSS 长连接、边缘分发前端、邮箱验证码登录，只做安全传输，不承载 Agent；板载 `/` 与公网 `/` 是同一份 UI。
MAX32666FTHR 两端固件都已完成（MAX 侧 LED/按键/审批/看门狗，Nano 侧 `cap_max` 与 UART 协议 v2），
只差 JH3 排针焊接后的实线联调。见 [云端中继](docs/devlog/2026-11-26-nano-cloud-relay.md)、
[MAX 点亮](docs/devlog/2026-11-30-max32666-bringup.md)、[Nano 侧 MAX 链路](docs/devlog/2026-12-01-cap-max-nano-side.md)。
电脑 Agent、主机侧 Docker/浏览器工具、Tailscale/UU 远程桌面作为后续高级功能。2026-09-12 新增 Nano 板载 SSH 客户端原型验证，不依赖额外 Agent 主机，见 [SSH 测试记录](docs/devlog/2026-09-12-ssh-prototype.md)。

## 首个可演示版本

2026-09-13 更新 [离线 PWA 与蓝牙控制](docs/devlog/2026-09-13-offline-ble-console.md)：已重做为原版 SolidJS Claw UI，板载 `/` 与 [公网控制台](https://nano-claw-console.nonesimple.workers.dev/) 共享构建产物，不再另做精简页面。蓝牙支持状态、STA 配网、SSH 管理及文字聊天；其他页面明确标注需要 Wi-Fi。公网缓存已验证，安卓真实安装仍待实测；静态网页分发不等于公网设备中继。

1. Nano 上启动完整 edge_agent，手机访问板载 Web 并配置网络及模型。
2. Agent 获取实际 IP、掩码和网关，组合发现工具识别局域网设备并展示证据。
3. 无家庭主机情况下，经公网入口访问同一 Agent。
4. 接入 MAX32666 按键、状态灯及独立心跳。

## 文档

- [文档索引](docs/README.md)
- [项目定义](docs/project-brief.md)
- [需求与验收标准](docs/requirements.md)
- [系统架构](docs/architecture.md)
- [硬件方案](docs/hardware.md)
- [开发路线图](docs/roadmap.md)
- [比赛节点与提交清单](docs/competition.md)
- [资料来源](docs/sources.md)
- [架构决策记录](docs/decisions/0001-structured-command-boundary.md)
- [开发日志](docs/devlog/2026-09-04-bootstrap.md)

## 仓库状态

管理面现已改为 HTTPS + 所有者登录，秘密配置不回显，并取消 NVS/FAT 的自动擦除恢复。当前 DHCP 地址更新为 `https://192.168.10.103/`，证书和访问说明见 [管理面加固验收](docs/devlog/2026-09-12-security-hardening.md)及[地址更新记录](docs/devlog/2026-09-13-web-ssh-full-auto.md)。本阶段未启用板端存储加密或 Secure Boot。

2026-09-13 手机网页新增「主机与自动化」：主机/凭据/指纹管理、审批后执行，以及一键 Full Auto（所有已启用已配置主机，无逐次审批）。模式重启保留，关闭恢复原逐机权限，停用和指纹校验仍生效；真实 Agent 两次工具调用、18.19 秒完成 Full Auto SSH 主机名查询。详见 [网页管理与 Full Auto 验收](docs/devlog/2026-09-13-web-ssh-full-auto.md)。

固件源码已通过 Git submodule 引入，Nano 板级配置和构建说明见 [固件工作区](firmware/README.md)。2026-09-12 已连家庭 Wi-Fi 并接入 MiniMax，实测 Agent 自行编写/执行板端 Lua，并通过 SSH 在指定 Ubuntu 上执行 Bash、grep 和网络查询，见 [MiniMax Agent 实机验证](docs/devlog/2026-09-12-minimax-agent-validation.md)。最新固件增加多网络自动恢复、板端 SSH 主机/凭据/权限 CLI、长期记忆验收及原生 LAN 分页发现，详见 [四阶段验收](docs/devlog/2026-09-12-four-stage-acceptance.md)。Agent 不接 OneSSH/MCP，SSH 任意命令默认需所有者单次审批；显式授予 exec 仍不是沙箱。公网中继尚未实现，配置和凭据尚未加密，不应直接暴露公网配置入口。

私密订单与通知 PDF 含个人信息，只保留在本地并由 `.gitignore` 排除。原始开箱照片体积较大且含设备/时间元数据，也暂不纳入 Git；发布前应选择、旋转、压缩并清除元数据，再把公开版本放入 `docs/assets/`。
