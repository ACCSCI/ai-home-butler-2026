# 作品提交帖（草稿）

> 用途：EEWorld 2026 DigiKey “创想生活” DIY 设计大赛 · 作品提交帖。
> 方括号里的 `[待补]` 是还需要补的实物照片或录屏，其余内容均已可交付。

## 一、设计名称与作品简介

**设计名称：AI 家庭设备管家 —— 不依赖常驻主机的家庭数字设备边缘运维终端**

家里的 NAS、路由器、Home Assistant、摄像头越来越多，管理它们通常要装手机 App、开 SSH 客户端，或者把一台电脑常年开着当跳板。这个作品把“管家”直接放进一块 Arduino Nano ESP32：板上运行完整的 ESP-Claw `edge_agent`，自己连 Wi-Fi、自己发现局域网设备、自己调用工具执行操作、自己保存记忆，并提供 HTTPS 管理界面；需要推理时调用云端大模型，但**不依赖任何常驻电脑或云端 Agent**。

第二块板 MAX32666FTHR 是硬件协处理器：负责 RGB 状态指示、高风险操作的**实体审批按键**、以及独立于 Nano 的心跳看门狗。两块板用 UART 上的自定义帧协议通信，各用各的 USB 供电，互不拖累。

公网访问通过 Cloudflare Worker + Durable Object 中继实现：板子主动建立出站 WSS 长连接，家里不需要公网 IP、不需要端口映射；公网入口与板载入口是**同一份前端**，边缘只做传输与鉴权，Agent 始终在板上。

## 二、系统框图

![系统框图](assets/architecture-overview.png)

（矢量版：[architecture-overview.html](assets/architecture-overview.html)，1680×1180 手绘 SVG，可直接改字重渲染）

数据流分层：

1. **局域网**：手机浏览器 → `https://<板子 IP>/`，板载 HTTPS，owner 登录 + CSRF。
2. **公网**：手机 → `https://relay.accsci.top` → Worker（鉴权 + 静态前端）→ Durable Object → 板子主动连出的 WSS。
3. **推理**：板子 → OpenAI 兼容 API（`deepseek-v4.1-flash`），只传对话与工具结果，不传设备凭据。
4. **实体**：Nano ↔ MAX，UART1 115200，帧格式 `A5 5A | type | len | payload | CRC16`。
5. **被管设备**：板子 → 局域网设备的 SSH / HTTP / 端口发现。

## 三、各部分功能实现与解析

### 3.1 板载 HTTPS 管理面（Nano）

- 实现：`firmware/esp-claw/application/edge_agent` 内的 `http_server` 组件，443 端口 + 自签证书；owner 账号登录、会话 cookie、CSRF 校验、秘密不回显。
- 解析：管理面与 Agent 同进程，配置（Wi-Fi、模型、凭据）写 NVS，记忆与技能写 FATFS，重启保留。
- 证据：`docs/devlog/2026-09-12-security-hardening.md`、`docs/devlog/2026-09-13-web-ssh-full-auto.md`。

### 3.2 板载 Agent 与工具调用

- 实现：`claw_core` 负责 Agent 循环与会话；能力以 `claw_capabilities/cap_*` 组件形式注册（`cap_lan`、`cap_ssh`、`cap_http_request`、`cap_max`、`cap_lua`、`cap_scheduler`），统一经 `/api/capabilities` 暴露，LLM 以 JSON 参数调用。
- 解析：工具在板上执行，模型只看到参数与结果；高风险能力标记 `ROOT_AGENT_ONLY`，不开放给外部输入。
- 证据：`docs/architecture.md` 第 4–5 节。

### 3.3 局域网设备发现与控制

- 实现：`cap_lan` 用实际 IP/掩码/网关算网段，分页扫描 22/80/443（`components/claw_capabilities/cap_lan/src/cap_lan.c:23`），结果落 inventory；`cap_http_request` 与 `cap_ssh` 负责具体操作。
- 实测：扫描到 `192.168.2.231:80`（`open_ports:[80]`，`duration_ms≈23050`）；`GET /devices` 200，`PUT /devices/lamp?on=true` 200，电脑侧 `updated_at` 与板上回读一致。
- 证据：`docs/devlog/2026-12-01-cap-max-nano-side.md`、`firmware/esp-claw/components/claw_capabilities/cap_lan`。

### 3.4 公网中继（Cloudflare）

- 实现：`web/relay/`（Worker + Durable Object，`new_sqlite_classes`）。板端 `relay_client` 组件连出 `wss://relay.accsci.top/device/<id>/ws?token=…`，收发 `req`/`res` JSON 帧；`/ws/webim` 另做双向桥，供在线聊天使用。
- 解析：Worker 注入 Basic 凭据把浏览器请求转发给板子；Durable Object 只保留最新 socket、按帧计数（4000 帧/天配额）；前端由边缘静态分发（`run_worker_first:true`），因此公网与板载 UI 完全一致。
- 三个坑：`*.workers.dev` 在国内不可达（换自定义域名）、Cloudflare 会剥掉 Worker 设置的 `Content-Encoding`、板子 gzip 流经中继缺尾字节（最终改为边缘分发前端绕开）。
- 证据：`docs/devlog/2026-11-26-nano-cloud-relay.md`。

### 3.5 邮箱验证码登录（better-auth + D1 + Cloudflare Email）

- 实现：`web/relay/src/auth.js` + `dbschema.js`，D1 存 user/session/account/verification；`emailOTP` 插件，验证码 10 分钟有效、3 次尝试；只用 Cloudflare Email Sending 发信（`from nano@accsci.top`），无第三方邮件服务。
- 解析：`drizzleAdapter(db,{provider:'sqlite',schema})`——直接把 drizzle 实例传给 `database:` 会被当成 Kysely dialect（`dialect.createDriver is not a function`），这是本次最主要的坑。
- 兜底：保留一次性访问码通道；`/logout` 同时清 `nrelay_auth` 与 better-auth 会话 cookie。
- 证据：`web/relay/README.md`、`docs/devlog/2026-11-26-nano-cloud-relay.md` 追加节。

### 3.6 MAX32666FTHR 硬件协处理器

- 实现：`firmware/max32666/main.c`（MSDK + GCC 14.2）。RGB 状态机（吸引态三色轮转 / 链路正常绿 / 待审批蓝闪 / 批准绿蓝 / 拒绝红 / 失联红闪）；按键短按批准、长按 ≥1.2 s 拒绝；3 s 收不到 Nano 帧即判链路丢失；1 Hz 心跳帧带 uptime、灯状态、按键状态与 flags。
- 解析：协议 v2（`0x01` 心跳、`0x02/0x03` ping/pong、`0x10/0x11` 审批、`0x20/0x21` 灯控），CRC16-CCITT；两端各自维护对端存活状态。
- 实测：批准 `waited=449ms`、拒绝 `waited=1833ms`、超时 `15000ms`、失联 `3001ms`；FLASH 44,668 B / 1 MB，SRAM 3,380 B。
- 证据：`firmware/max32666/README.md`、`docs/devlog/2026-11-30-max32666-bringup.md`。

### 3.7 Nano 侧 MAX 链路（`cap_max`）

- 实现：`firmware/esp-claw/components/claw_capabilities/cap_max/`。UART1 TX=GPIO43 / RX=GPIO44，115200；`max_link_task` 每 1 s 发 ping、每 50 ms 读串口；同时注册 `max` 控制台命令与 `max_cli` 能力。
- 解析：能力入口是 `{"command_line":"max status|ping|led …|approval TTL TEXT…|await MS"}`；断链时 `led`/`approval` 直接返回 `{"ok":false,"error":"link_down"}` 并给出排查提示。
- 实测：`max status` 返回 `uart_ready:true, link:false, tx_frames:3`（排针未焊，符合预期）；`cap call max_cli` 可调用。
- 证据：`docs/devlog/2026-12-01-cap-max-nano-side.md`。

## 四、物料清单

| 物料 | 数量 | 来源 | 作用 |
| --- | ---: | --- | --- |
| MAX32666FTHR# | 1 | DigiKey 订单（ADI 必选物料） | 硬件协处理器：状态灯、实体审批、看门狗 |
| Arduino Nano ESP32 with headers（ABX00083） | 1 | DigiKey 订单 | 主控：完整 edge_agent、Web UI、发现与控制 |
| MAX32625PICO | 1 | MAX32666FTHR 套件附带 | SWD 烧录 + CDC 串口桥（非独立采购件） |
| USB-C 线 / Micro-USB 线 ×2 | 3 | 自备 | 供电与烧录 |
| 母-母杜邦线 | 3 | 自备 | UART TX/RX/GND |
| 3 针排针 | 1 | FTHR 附件 | JH3 焊接用（当前未焊，见“尚待完成”） |

完整说明（含不接 3V3、不需要 SD 卡/电平转换）见 [物料清单](bom.md)。

**两块下单物料的作用**：

- **MAX32666FTHR**：把人机确认放在硬件上。高风险动作由 Cortex-M4F 控制实体按键与灯，Nano 死机也能独立报警，是“可审计的物理确认”这一层的载体。
- **Nano ESP32**：把 Agent 放在边缘。它在板上完成设备发现、工具执行、记忆保存与 HTTPS 服务，云端只提供推理，因此断网后本地功能仍在。

## 五、源码结构与构建使用

```
firmware/esp-claw/          ESP-IDF 应用（Nano）
  application/edge_agent/   入口 main.c
  components/claw_capabilities/cap_max/   Nano ↔ MAX 链路
  components/relay_client/   出站 WSS 中继客户端
firmware/max32666/          MSDK 工程（MAX）
web/relay/                  Cloudflare Worker + Durable Object + 前端
scripts/                    串口控制台、烧录、PC 端 CLI
docs/                       架构、BOM、开发日志、接线图
```

### 构建 Nano

```powershell
. .\scripts\idf-shell.ps1 -BuildOnly
cd firmware\esp-claw\application\edge_agent
idf.py reconfigure        # 新增组件后必须
idf.py build
idf.py -p COM3 app-flash  # 只刷应用区，保留 NVS/FATFS
```

### 构建并烧录 MAX

```powershell
cd firmware\max32666
make -j8                  # 需要 arm-none-eabi-gcc 14.2 与 GNU make
pyocd pack install MAX32665
pyocd flash -t MAX32665 -e chip build/max32666.elf
# 注意：内建的 -t max32666 目标会 "flash algorithm overflowed stack" 只写前 1 KB
```

### 部署中继

```powershell
cd web\relay
$env:HTTPS_PROXY='http://127.0.0.1:7897'
npx wrangler deploy
```

### 首次使用

1. 板子首次启动进 AP 模式（`esp-claw-xxxx`），手机连上后在网页里配置 Wi-Fi 与模型。
2. 浏览器打开 `https://<板子 IP>/`，用 owner 账号登录。
3. 公网访问打开 `https://relay.accsci.top/login`，用白名单邮箱收验证码登录。
4. PC 端日常操作可以用 `scripts/nanoctl.ps1`（自动从公网中继解析板子当前 IP），
   或 `scripts/max-console.ps1` 连 MAX 的串口控制台。

每条能力对应的复现命令与期望输出见 [验收与复现清单](verify.md)。

## 六、演示视频

[待补] 见 [演示视频脚本](demo-script.md)（3 分 20 秒，七个分镜，含旁白稿与拍摄检查表）。

## 七、公开链接（未登录环境可访问）

| 链接 | 未登录表现 |
| --- | --- |
| <https://relay.accsci.top/login> | 200，登录页（邮箱验证码 / 访问码） |
| <https://relay.accsci.top/> | 302 → `/login`；`/api/*` 返回 401 并附登录地址 |
| <https://nano-claw-console.nonesimple.workers.dev/> | 200，离线 PWA 静态页 |

## 八、原创与首发声明

本项目为本人在 2026 DigiKey 得捷“创想生活”DIY 设计大赛期间独立设计与实现，基于开源的 ESP-Claw 固件、Analog Devices MSDK 与 Cloudflare Workers 平台二次开发；除上述开源组件与平台外，作品主体代码、接线方案与文档均为原创，且**首次公开发布于 EEWorld 论坛**。第三方代码与许可在仓库中注明来源。

## 九、尚待完成（拍摄前更新本节）

- [ ] JH3 排针焊接 → MAX ↔ Nano 实线联调（S5/S6 需要）
- [ ] 成品照片（整机、接线特写、上电状态）
- [ ] 演示视频录制与上传
- [ ] 补充 MAX 实物审批的录屏（当前只有串口日志与模拟按键证据）
