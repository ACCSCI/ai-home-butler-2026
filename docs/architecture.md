# 系统架构

2026-09-13 蓝牙更新：新增 `ble_owner` 所有者管理服务，独占 NimBLE；手机离线 PWA 经双向 AES-256-GCM 会话直连 Nano，复用 SSH 管理、Full Auto、审批与 Wi-Fi 管理逻辑。`ble` IM 通道经 Event Router 进入同一板载 Agent，再独立回传，不替换原 Web 通道。独立随机所有者密钥通过 USB 导入；未配置时不开放 BLE 服务。

PWA 已重做为原版 `http_server/frontend_source` SolidJS Claw UI，保留布局、导航与页面，通过传输适配接入 BLE。`web/ble-console` 仅提供协议库与打包部署脚本；板载 `/` 与已发布 Workers 使用相同 HTML，旧 `/ble/` 跳转到 `/`。首次缓存需要可信 HTTPS，哈希路由及 Markdown 资源支持离线；手机可近场 BLE 控制，Nano 自己联网调用模型和 LAN SSH。BLE 暂支持状态、STA 配网、SSH 管理、文字聊天，其余页面明确要求 Wi-Fi。Workers 只分发界面，不是设备穿透中继。详见 [离线 PWA 与蓝牙实测](devlog/2026-09-13-offline-ble-console.md)，安卓真实安装仍待验收。

2026-09-13 实现更新：手机 HTTPS 网页已可管理 SSH 主机/只写凭据、探测并确认指纹、批准后执行命令；日常管理不再必须使用 USB CLI。所有者一键 Full Auto 全局覆盖已启用主机的逐次审批策略，重启保留；关闭恢复原逐机权限，仍检查停用状态和指纹，切换不重放旧待办。Agent 不能自行修改管理模式。详见 [网页管理与 Full Auto 验收](devlog/2026-09-13-web-ssh-full-auto.md)。公网入口与 MAX 联动仍未实现，以下独立运行架构包含尚未完成的设计目标。

管理面安全更新：HTTPS 443 + 所有者认证，写操作 CSRF 校验、WebSocket 握手前认证；配置秘密只写不回显，禁止因 NVS 初始化或 FAT 挂载失败自动擦除。NVS/Flash 加密及 Secure Boot 仍未开启，见 [加固记录](devlog/2026-09-12-security-hardening.md)。

2026-09-12 实现更新：Nano 已具备不依赖 LLM 的多网络恢复、直接 SSH 管理 CLI、持久记忆和原生 LAN 分页发现；电脑仅用于开发和本地所有者配置。Agent 通过 `ssh_cli` / `lan_cli` 调用板端模块，管理员凭据导入与审批不暴露为 Agent 工具。公网中继与 MAX32666 联动尚未实现。详见 [四阶段验收](devlog/2026-09-12-four-stage-acceptance.md)。

2026-12-01 实现更新（覆盖上面“尚未实现”的结论）：公网入口已落地为出站 WSS 中继
（Cloudflare Worker + Durable Object，自定义域名 `relay.accsci.top`，边缘分发前端、邮箱验证码登录、
`/api/*` 与 `/ws/webim` 双向转发），见 [Nano 云端中继](devlog/2026-11-26-nano-cloud-relay.md)；
MAX32666FTHR 的两端固件都已完成（MAX 侧 LED/按键/审批/看门狗 + Nano 侧 `cap_max` 能力与 UART 协议 v2），
只差 JH3 排针焊接后实线联调，见 [MAX 点亮](devlog/2026-11-30-max32666-bringup.md) 与
[Nano 侧 MAX 链路](devlog/2026-12-01-cap-max-nano-side.md)。

> 状态：独立运行方案草案
>
> 更新日期：2026-09-10

## 1. 核心结论

本项目以“无主机也能完整使用”为基础目标：

- Arduino Nano ESP32 运行完整 ESP-Claw `edge_agent`，承担 Agent Loop、板载 Web、局域网发现、Skills、记忆、自动化和 MCP；
- 手机在同一局域网内直接访问 Nano ESP32 的 Web 服务，不依赖电脑；
- 手机在公网通过 HTTPS 云端入口访问同一套功能；Nano 主动建立 WSS 中继连接，家中无需常驻主机；
- 云端大模型仅提供推理，ESP-Claw 在 Nano 上完成上下文组织、工具调用和执行闭环；
- MAX32666FTHR 是 Nano 的硬件协处理器，承担实体交互、独立心跳、状态提示和高风险操作审批；
- 电脑/N100 Agent、主机侧 Docker/浏览器工具、Tailscale 和远程桌面属于可选高级功能，不是基础系统依赖；
- 2026-09-12 增加板载 SSH 原型验证；扫描、发现和识别局域网设备仍是核心目标。

## 2. 独立运行架构

```mermaid
flowchart LR
    PHONE[手机浏览器]
    REMOTE[公网手机浏览器]
    RELAY[云端 HTTPS 入口 / WSS 中继]
    LLM[云端大模型 API]

    subgraph DEVICE[独立智能终端]
      subgraph NANO[Arduino Nano ESP32]
        WEB[板载 Web UI / API]
        AGENT[ESP-Claw edge_agent]
        DISC[局域网发现 Capability]
        MEM[Skills / Memory / Scheduler]
        MCP[MCP Client / Server]
        UART[MAX32666 UART Bridge]

        WEB <--> AGENT
        AGENT <--> DISC
        AGENT <--> MEM
        AGENT <--> MCP
        AGENT <--> UART
      end

      subgraph MAX[MAX32666FTHR]
        CTRL[确定性控制状态机]
        UX[按键 / RGB LED / IMU]
        WATCH[心跳与故障监测]
        AUDIT[审批与事件摘要]

        CTRL <--> UX
        CTRL <--> WATCH
        CTRL <--> AUDIT
      end

      UART <-- 3.3V UART --> CTRL
    end

    subgraph LAN[家庭局域网]
      ROUTER[路由器 / OpenWrt]
      NAS[NAS / 家庭服务器]
      HA[Home Assistant]
      CAMERA[摄像头 / IoT 设备]
    end

    PHONE <-- HTTP / WebSocket --> WEB
    REMOTE <-- HTTPS --> RELAY
    WEB <-- Nano 主动建立 WSS 连接 --> RELAY
    AGENT <-- HTTPS --> LLM
    DISC -. ICMP / ARP / mDNS / SSDP / TCP 探测 .-> LAN
```

基础版本同时提供局域网直连和公网中继两条访问路径。家中无需电脑；云端中继仅传递认证后的请求、事件和结果，Agent Loop、工具执行和设备清单仍在 Nano。云端中继是公网访问的服务依赖，其故障不影响局域网使用。

## 3. Nano ESP32 软件架构

```mermaid
flowchart TB
    subgraph APP[ESP-Claw application/edge_agent]
      HTTP[HTTP Server\n配置页 / Web IM / 设备页]
      CORE[claw_core\nAgent Loop / Tool Calling]
      CAP[claw_cap\nCapability Registry]
      ROUTER[claw_event_router\n事件与自动化]
      MEMORY[claw_memory / claw_skill]
      LUA[cap_lua / Lua Modules]
      MCPC[cap_mcp_client]
      MCPS[cap_mcp_server]
    end

    subgraph CUSTOM[本项目新增组件]
      BOARD[Arduino Nano ESP32\nBoard Manager 适配]
      LANDISC[cap_lan_discovery]
      INVENTORY[设备清单与指纹库]
      WEBAPI[设备发现 Web API]
      TUNNEL[出站 WSS 客户端 / 远程会话适配]
      MAXBRIDGE[cap_max32666 / UART Bridge]
    end

    subgraph IDF[ESP-IDF / FreeRTOS]
      WIFI[Wi-Fi / esp_netif]
      LWIP[lwIP]
      FAT[FATFS / NVS]
      DRIVERS[UART / GPIO / USB]
    end

    HTTP <--> WEBAPI
    TUNNEL <--> WEBAPI
    TUNNEL <--> CORE
    HTTP <--> CORE
    CORE <--> CAP
    CORE <--> ROUTER
    CORE <--> MEMORY
    CAP <--> LUA
    CAP <--> MCPC
    CAP <--> MCPS
    CAP <--> LANDISC
    CAP <--> MAXBRIDGE
    LANDISC <--> INVENTORY
    LANDISC --> WIFI
    LANDISC --> LWIP
    INVENTORY --> FAT
    MAXBRIDGE --> DRIVERS
    BOARD --> APP
```

Arduino Nano ESP32 当前不在 ESP-Claw 的已适配板卡列表中，需要新增 Board Manager 定义，至少验证：

- ESP32-S3 双核启动与 240 MHz 配置；
- 16 MB Flash 分区表；
- 8 MB Octal PSRAM；
- USB Serial/JTAG 控制台；
- 板载 RGB LED 和可用 UART 引脚；
- `edge_agent` Web UI 在手机浏览器上的内存和响应表现。

## 4. 首个 Capability：局域网设备发现

### 4.1 能力边界

`cap_lan_discovery` 只做资产发现、服务识别和状态观察，不尝试绕过认证或利用漏洞。发现功能不需要 SSH 凭据；独立的 `cap_ssh` 原型使用用户明确提供的测试设备凭据。

### 4.2 发现流水线

```mermaid
flowchart LR
    NET[读取本机 IP / 掩码]
    CIDR[确定扫描网段]
    PASSIVE[监听与查询\nmDNS / SSDP]
    ACTIVE[轻量主动探测\nICMP / ARP]
    PORTS[有限 TCP 端口探测]
    MERGE[合并 IP / MAC / 主机名 / 服务]
    CLASSIFY[设备类型与置信度]
    STORE[保存设备清单]
    SHOW[Web UI 与 Agent 工具结果]

    NET --> CIDR
    CIDR --> PASSIVE
    CIDR --> ACTIVE
    PASSIVE --> MERGE
    ACTIVE --> PORTS
    PORTS --> MERGE
    MERGE --> CLASSIFY --> STORE --> SHOW
```

扫描范围不固定为 `/24`。工具先读取实际接口 IP、子网掩码、网关和可用路由信息，计算直连网段；Agent 根据这些信息、服务广播和探测结果选择地址、协议、端口及下一轮任务。用户可指定自己的其他可达网段，Agent 不把地址外形当作拓扑证据。ARP 与链路本地发现不能跨越路由器，设备隔离或防火墙也可能限制可见范围。

工具应提供 `network_context`、`discover_services`、`probe_hosts`、`probe_ports`、`scan_status`、`scan_cancel` 等可组合能力。探测以异步任务分批执行，结果分页返回；并发、超时和结果容量根据可用内存与连接数限制。Agent 可在运行时调整参数、组合工具和 Lua 脚本，不用把每种设备和流程写死。资源约束由固件执行，避免一次大任务挤占 Web、TLS 或 Agent 的内存。

以下服务是供 Agent 参考的起始线索，不是固定端口白名单；单凭开放端口不能确认品牌或设备类型：

| 端口/协议 | 可能设备或服务 | 说明 |
| --- | --- | --- |
| mDNS | Home Assistant、打印机、开发设备 | 获取服务类型和主机名 |
| SSDP/UDP 1900 | 路由器、摄像头、媒体设备 | 解析设备描述地址 |
| TCP 80/443 | 路由器、NAS、摄像头、Web 服务 | 只建立连接或读取有限公开元数据 |
| TCP 445 | NAS / SMB | 只标记服务存在 |
| TCP 5000/5001 | 常见 NAS 管理服务 | 只标记服务存在 |
| TCP 8123 | Home Assistant | 识别 HA Web 服务 |
| ICMP/ARP | 通用在线设备 | 判断主机是否在线 |

设备记录建议格式：

```json
{
  "id": "mac-or-derived-id",
  "ipv4": "192.168.1.20",
  "mac": "00:00:00:00:00:00",
  "hostname": "homeassistant.local",
  "vendor": "unknown",
  "device_type": "home_assistant",
  "services": ["mdns:http", "tcp:8123"],
  "first_seen": 0,
  "last_seen": 0,
  "confidence": 0.92
}
```

### 4.3 扫描时序

```mermaid
sequenceDiagram
    participant U as 手机用户
    participant W as Nano Web UI
    participant A as ESP-Claw Agent
    participant D as cap_lan_discovery
    participant M as MAX32666
    participant L as 局域网

    U->>W: 点击“扫描”或输入“发现家中设备”
    W->>A: 创建扫描请求
    A->>D: network_context / discover_services
    D-->>A: 实际网段与服务线索
    A->>D: 按线索创建参数化探测任务
    D->>M: scan_started
    M-->>U: RGB LED 显示扫描中
    D->>L: mDNS / SSDP / ICMP / 有限端口探测
    L-->>D: 设备与服务响应
    D->>D: 去重、分类、更新设备清单
    D->>M: scan_finished(count, status)
    M-->>U: LED 显示成功或异常
    D-->>A: 结构化设备列表
    A-->>W: 生成摘要和建议
    W-->>U: 展示设备卡片与扫描详情
```

## 5. MAX32666FTHR 的基础职责

第一阶段 SSH 原型已验证只读巡检；2026-09-12 随后加入本地显式启用的通用 `ssh_exec`，MiniMax 已自主完成只读命令查询。工具本身不是只读沙箱，尚需强制审批和权限隔离，详见 [实机验证](devlog/2026-09-12-minimax-agent-validation.md)。MAX32666 仍规划承担可见且可测试的功能：

- Nano/Agent 在线心跳监测；
- 扫描开始、完成、异常的 RGB LED 状态；
- 按键触发一次局域网扫描；
- 记录最近一次扫描结果摘要；
- Nano 卡死或长时间无心跳时进入故障状态；
- 为后续设备控制和高风险操作预留实体审批机制。

2026-12-01 实现状态：上面 6 条里前 5 条已在 MAX 固件里实现，第 6 条（实体审批）也已落地，
但接线尚未完成（JH3 排针待焊），所以还只是“两端都就绪、线路未通”。
落地形态：Nano 侧 `cap_max`（`max_cli` 能力 + `max` 控制台命令）通过 UART1/GPIO43-44 与 MAX 通信，
协议 v2 含 heartbeat / nano_ping / approval_req / approval_resp / led_set / led_ack，
CRC16-CCITT，115200 8N1；链路看门狗 3.5 s，审批短按批准、长按拒绝、TTL 到期超时。
上面的状态映射表因此调整为实现值：未连过 Nano 三色轮转、链路正常绿灯常亮、等待审批蓝灯 250 ms 闪、
刚批准绿+蓝 0.6 s、刚拒绝或超时红灯 0.6 s、心跳丢失红灯闪。细节见
[Nano 侧 MAX 链路](devlog/2026-12-01-cap-max-nano-side.md)。

建议状态映射：

| 状态 | RGB 表示 | 按键行为 |
| --- | --- | --- |
| 未配网 | 蓝色慢闪 | 长按进入配网状态 |
| Agent 就绪 | 绿色常亮 | 短按启动扫描 |
| 正在扫描 | 蓝色快闪 | 忽略重复触发 |
| 发现异常 | 黄色闪烁 | 短按确认告警 |
| Nano 心跳丢失 | 红色常亮 | 长按执行受控恢复 |

## 6. 可选高级主机层

```mermaid
flowchart LR
    PHONE[远程手机]

    subgraph OPTIONAL[可选电脑 / N100]
      HOSTAGENT[高级 Agent]
      DASH[增强 Web Dashboard]
      OPS[SSH / Docker / 浏览器工具]
      VPN[Tailscale]
      REMOTE[UU远程或其他远程桌面]
    end

    NANO[Nano ESP32\nESP-Claw + MCP]
    LAN[家庭设备]

    PHONE <-- Tailscale --> VPN
    PHONE -. 远程桌面 .-> REMOTE
    DASH <--> HOSTAGENT
    HOSTAGENT <--> OPS
    HOSTAGENT <-- MCP --> NANO
    OPS --> LAN
```

高级主机层可以提供 SSH、Docker、浏览器自动化、大型数据库和更丰富的 UI，但它被拔掉后不能影响 Nano 的本地 Agent、Web、扫描和基本自动化。

## 7. 远程访问边界

### 本地访问

基础版本由 Nano 直接提供局域网 Web 服务，手机通过本地 IP 或 mDNS 名称访问。这条路径不需要电脑和云端中继；只有自然语言推理需要连接模型 API。

### Tailscale

ESP32 不是 Tailscale 官方客户端支持的平台，不能把标准 `tailscaled` 直接放进 Nano 固件。Tailscale 可作为兼容方案：由家庭现有路由器、NAS 或可选电脑运行 Tailscale 子网路由，再从外部访问 Nano 的局域网地址。

### UU远程

已确认指网易 UU远程桌面。它用于可选电脑层的远程桌面访问，不承担基础系统的公网传输。

### 真正无主机的远程访问

这是基础系统和比赛 MVP 的必需功能。拟采用 Nano 主动建立出站 WSS 连接到云端中继，手机通过 HTTPS 公网入口使用 Web UI。无需家庭端口映射、电脑或 Tailscale 子网路由。

本地和公网入口复用同一套前端与设备 API 语义：本地前端由板载 Web 服务提供，公网前端由云端提供；远程请求通过中继转到 Nano 的处理器。新增远程适配器桥接聊天、扫描进度、任务取消和结果查询，需与上游本地 Web API 联调验证。云端不执行 Agent Loop。

中继设计包括用户登录、首次设备配对、设备独立凭据、连接保活、退避重连和有界消息队列。请求具有唯一编号和截止时间；断线重连不能自动重放已执行动作。遥测和扫描结果分块分页，防止大响应挤占板上内存。云端部署供应商与域名尚未选择，不影响当前架构定义。

## 8. 数据与安全边界

- 仅扫描用户拥有或明确授权的局域网；
- SSH 原型只使用本机 USB 配置的测试目标与密码，认证前验证固定主机密钥；凭据不进入 Agent 工具参数或对话上下文，生产化前须完善加密存储与授权机制；
- 探测目标来自实际网络上下文或用户指定范围，协议和端口由 Agent 按线索选择；
- 公网 Web 通过认证中继访问，板载管理端口不做直接公网映射；
- LLM 只获得必要的设备摘要，不上传 MAC 等不必要的唯一标识；
- MCP Server 默认只在可信局域网启用，后续增加设备配对与调用方认证；
- 扫描记录写入本地 FATFS，并提供容量上限和过期清理策略；
- Lua 动态能力需要限定可用模块和资源配额。

## 9. 第一阶段验收标准

1. Nano ESP32 可独立启动完整 `edge_agent`；
2. 手机通过局域网打开板载 Web 并完成 Agent 对话；
3. Agent 可调用 `lan_scan` 工具扫描当前网段；
4. 至少通过 mDNS、SSDP 和一种主动探测发现设备；
5. Web 页面展示 IP、主机名、服务、类型、首次/最近发现时间；
6. MAX32666 可用按键触发扫描，并通过 RGB LED 展示状态；
7. 拔掉电脑后以上功能仍然正常；
8. 无云端模型时仍可手动扫描和查看设备清单。
9. 家中电脑全部关闭，手机关闭 Wi-Fi、使用蜂窝网络，仍可登录公网入口、与板上 Agent 对话、启动扫描并查看结果；
10. 使用不同子网掩码的测试网络验证扫描范围随网络配置变化，不固定为 `/24`；大网段任务可分批、可取消，Web 持续可用。

## 10. 实现顺序

1. 集成 ESP-Claw 上游源码并建立可持续同步方式；
2. 新增 Arduino Nano ESP32 Board Manager 适配；
3. 烧录完整 `edge_agent`，验证 Wi-Fi、Web、PSRAM、Flash 和模型 API；
4. 实现 `cap_lan_discovery` 最小版本：网段识别、mDNS、SSDP、ICMP；
5. 增加有限 TCP 服务探测、设备合并和分类；
6. 在板载 Web 中增加设备清单和扫描进度；
7. 定义 Nano 与 MAX32666 的 UART 协议；
8. 完成 MAX32666 心跳、LED和按键扫描触发；
9. 做断网、超时、重复扫描和低内存测试；
10. 实现必需的云端中继、Nano WSS 适配器和公网 Web，并完成无主机蜂窝网络验收；
11. 基础版本完成后，再开展可选高级电脑 Agent、Tailscale 和 UU远程兼容工作。

## 11. 决策状态

| ID | 决策 | 状态 |
| --- | --- | --- |
| D1 | 基础系统不依赖电脑/N100 | 已确定 |
| D2 | Nano 运行完整 ESP-Claw `edge_agent` | 已确定 |
| D3 | Nano 提供手机可访问的板载 Web | 已确定 |
| D4 | Nano 本机集成 SSH 客户端作为 Agent 工具；先验证单设备只读巡检 | 2026-09-12 用户确认，取代此前暂不做 SSH 的决定 |
| D5 | 首个目标为局域网扫描发现 | 已确定 |
| D6 | 电脑 Agent 属于可选高级功能 | 已确定 |
| D7 | Tailscale 通过现有子网路由或高级主机提供 | 技术约束，已记录 |
| D8 | 基础版本必须支持无主机公网访问，拟采用出站 WSS 云端中继 | 需求已确定，传输方案为工程提案 |
| D9 | UU远程指网易远程桌面，仅用于可选电脑层 | 已确定 |
| D10 | 按实际网络配置发现网段，由 Agent 动态规划扫描 | 已确定 |
