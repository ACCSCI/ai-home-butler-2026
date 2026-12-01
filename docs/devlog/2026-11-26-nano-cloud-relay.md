# Nano 云端中继与今日收尾

## 一句话

Nano 现在**不需要公网 IP、不需要在路由器上开任何端口**，就能从任意网络用手机或电脑打开自己的完整管理界面；同时把模型切换到了 OpenCode Zen，修掉了长期记忆索引损坏导致的对话失败。

## 今天做了什么

### 1. 模型切换到 OpenCode Zen

板子原来接的是 MiniMax（`api.minimax.cn/anthropic/v1`），调用返回 `HTTP 402: insufficient balance`，对话直接失败。

通过板子自己的配置 API 改成 OpenAI 兼容后端：

```
backend     anthropic_compatible → openai_compatible
base_url    https://api.minimax.cn/anthropic/v1 → https://opencode.ai/zen/v1
model       MiniMax-M3 → deepseek-v4.1-flash
auth_type   none → bearer
```

配置写入后需要重启生效（接口返回的提示也是如此），重启后实测两轮工具调用：

```
tool_call  name=http_request  →  HTTP 200
assistant> Device name: Taishan Pi (simulated device) / Temperature: 23.5 °C

tool_call  PUT /devices/lamp?on=false  →  HTTP 200
assistant> Lamp is OFF. ✅
```

### 2. 修掉长期记忆索引损坏

每次对话都在上下文收集阶段失败：

```
E claw_memory: Failed to parse memory index: /fatfs/memory/memory_index.json
W claw_core: context provider collect failed request=1 provider=Long-term Memory err=ESP_FAIL
E claw_core: request=1 failed: ESP_FAIL
```

用板子的 `move_file` 能力把损坏文件改名保留（`memory_index.json.bad`），记忆模块自行重建。之后上下文正常加载（Long-term Memory 1359 字节 / Skills 2632 / Tools 14828）。

### 3. 局域网发现 → 控制闭环（当时代理设备跑在电脑上）

- `lan scan 224 32` → `{"ok":true,"hosts":[{"ip":"192.168.2.231","tcp_responded":true,"open_ports":[80]}],"inventory_saved":true}`，耗时 23 秒
- 板子 `http_request` GET `/devices` → 200，读到设备名与温度
- 板子 PUT `/devices/lamp?on=true` → 200，电脑侧回读 `updated_at` 与之一致

设备模拟器为此改了两处（[device_service.py](../../scripts/taishan/simulator/device_service.py)，8 项单测仍全过）：

- 支持 `X-Device-Token` 头：ESP32 的 console 断词器遇到空格会把命令行截断，`Authorization: Bearer xxx` 传不进去
- 支持 `PUT /devices/lamp?on=true|false`：同理，body 里的引号会被吃掉

### 4. 云端中继（今天的重点）

`cloudflared` 装不进 ESP32（Go 二进制 + QUIC/HTTP2 + 完整用户态），所以按架构文档实现同思路的出站隧道：

```
手机/电脑 ──https──► relay.accsci.top   (Cloudflare 边缘，真证书)
                       └─ Worker + Durable Object
                            ▲ wss（板子主动拨出，位置无关）
                       Nano ESP32
```

代码在 [web/relay](../../web/relay/)：

| 文件 | 作用 |
| --- | --- |
| `src/index.js` | Worker 路由 + Durable Object（设备连接、请求转发、配额账本） |
| `public/index.html` | 板子的前端构建产物，由边缘直接分发 |
| `test/fake-device.mjs` | 本地假设备，用于不带固件验证链路 |
| `README.md` | 协议、路由、部署说明 |

固件侧新增组件 [`components/relay_client`](../../firmware/esp-claw/application/edge_agent/components/relay_client/)：

- `esp_websocket_client` 连 `wss://…/device/nano/ws?token=…`
- 收到 `req` 帧后用 `esp_http_client` 请求本机 `https://127.0.0.1`，证书钉住板子自己的证书
- 响应打包成 `res` 帧（文本走 JSON 字符串，二进制走 base64）
- 断线由 `esp_websocket_client` 自动重连，`main.c` 在 `http_server_start()` 之后启动，失败不致命

## 踩到的坑（都验证过）

1. **`*.workers.dev` 在国内被墙**：板子直连该域名 `esp-tls` 超时；同一台板子访问 `www.cloudflare.com` 和自定义域名都正常。所以 Worker **必须挂自定义域名**。
2. **Cloudflare 会剥掉 Worker 设置的 `Content-Encoding`**：响应体仍是 gzip 字节，但头没了，浏览器把压缩数据当文本渲染成乱码。用专门端点 `GET /__relay/ce-test` 复现确认。
3. **板子的 gzip 流经中继后缺尾部字节**：`raw inflate` 能出 310 KB 但剩 7 字节，`DecompressionStream` 报 `incomplete data`。
   → 最终不搬前端：**UI 由边缘分发，只有 `/api/*` 转发给板子**，这也是架构文档原本的设计。
4. **Durable Object 会留住旧 socket**：重连后 `getWebSockets()` 可能同时返回新旧两条，请求被发给死连接。用 `serializeAttachment` 记录握手时间挑最新，并在 `hello` 时关闭其它连接；排障期间还发现早先的本地假设备进程一直连着同一个 DO。
5. **`esp_console_split_argv` 不支持空格**：`cap call` 的 JSON 里只要有空格就会被截断，`Bearer <token>` 因此传不进去。固件改成无空格写法（查询参数 + 自定义头）。

## 验收证据

```
GET  https://relay.accsci.top/healthz            → ok
GET  https://relay.accsci.top/                   → 310,938 字节 <title>ESP-Claw Settings</title>
POST https://relay.accsci.top/login  (访问码)     → 303 + HttpOnly 签名 cookie（7 天）
GET  https://relay.accsci.top/api/status         → {"wifi_connected":true,"ip":"192.168.2.72",…}
GET  https://relay.accsci.top/__relay/info       → {"device_online":true,"sockets":1,"quota":{…}}
浏览器截图：公网域名打开后是完整原版界面，侧边栏、系统状态、网络信息全部来自板子
```

## 已知问题与边界

- **局域网曾双向不通（已澄清）**：当初判断为路由器客户端隔离，实际是电脑和板子连了不同 SSID（电脑 HONORGATER/192.168.3.x、板子 FastWiFi/192.168.2.x）。两边切到同一 SSID 后 ping 与 HTTPS 都通，不是 AP 隔离。
- **聊天页 `/ws/webim` 未代理**：中继目前只转发 HTTP API，在线聊天在公网域名下不可用，其余页面正常。
- **中继注入板子凭据**：为了让浏览器只登一次，Worker 用 `OWNER_BASIC` 秘密代替浏览器提交 Basic 头。中继因此持有板子的所有者凭据——这是单用户自建中继的取舍，换多用户时应改用 Cloudflare Access。
- **设备令牌编译进固件**（`CONFIG_RELAY_CLIENT_URL` 的查询参数里），发布前应移到 NVS 或网页配置。
- 中继配额默认 4000 帧/天/设备，30 秒心跳约 2880 帧，余量不大；心跳可放到 60 秒。

## 下一步

1. 路由器侧确认 AP 隔离，恢复局域网直连（演示时局域网与公网两条路都要能用）。
2. `/ws/webim` 的 WebSocket 转发。
3. MAX32666FTHR 仍是零代码——这是唯一影响参赛资格的缺口。

---

# 追加：邮箱验证码登录（2026-11-30）

访问码能用，但"把一长串访问码记住/转发给手机"不是产品该有的体验。这轮把登录换成
**邮箱一次性验证码**，访问码降级成兜底通道（邮件挂掉时不至于把自己锁在门外）。

## 技术选型

- **better-auth 1.7.28**（用户指定）+ D1 存会话/验证码 + `drizzle-orm` 访问 D1。
- **邮件不接第三方**：Cloudflare Email Sending 是 zone 级绑定，Worker 里直接
  `env.EMAIL.send({to, from, subject, text})`，`from` 用 `nano@accsci.top`，实测 messageId 正常返回。
- 白名单只有一个邮箱（`ALLOWED_EMAIL`）：非白名单发码直接 403，连邮件都不发。

## 结构

```
web/relay/
├── schema.sql        # user / session / account / verification 四张表
├── src/auth.js       # createAuth(env) + sessionEmail(env, request)
├── src/dbschema.js   # drizzle 表定义（列名与 schema.sql 一一对应）
├── src/loginpage.js  # 两步表单：邮箱 → 验证码；底部"使用访问码登录"
└── src/index.js      # /api/auth/* 在鉴权闸之前；authorized() 增加会话校验
```

## 又踩了三个坑

1. **`betterAuth({ database: drizzle(env.AUTH_DB) })` 直接爆 500**：
   `TypeError: dialect.createDriver is not a function at new Kysely … at createKyselyAdapter`。
   better-auth 把 drizzle 实例当成 Kysely dialect 了。必须显式包一层
   `drizzleAdapter(db, { provider: 'sqlite', schema })`，并且 drizzle 实例也要带 schema，
   否则 adapter 找不到 `user`/`session` 表。
2. **时间戳单位**：better-auth 的 SQLite 约定是 `mode: 'timestamp'`（秒）。用毫秒会导致
   验证码"刚发就过期"或会话 7000 天。
3. **登录页访问码表单原本没有 `method`**：按回车会把访问码拼进 URL（`/login?key=...`，
   既失败又泄露到历史记录）。改成 `method="post" action="/login"` 后正常，且通过 303 回 `/`。

## 顺手补的两处

- 边缘分发的前端里**没有退出入口**（板子原版界面本来就不需要登录）。Worker 在返回 HTML 时
  注入一个右下角角标 `邮箱 · 退出`，`/logout` 同时清 `nrelay_auth` 和
  `__Secure-better-auth.session_token` 两种 cookie。
- 错误文案中文化：`email_not_allowed` / `INVALID_OTP` / `rate_limited` 等映射成中文提示。

## 验收（2026-11-30，全部实测）

```
POST /api/auth/email-otp/send-verification-otp  {email,type:"sign-in"} → 200 {"success":true}
  └─ D1 verification 表出现 sign-in-otp-<email> 行，expiresAt = 现在 + 600s
  └─ 邮箱收到 "Nano relay 登录验证码：xxxxxx"（Cloudflare Email Sending）
POST /api/auth/sign-in/email-otp {email,otp} → 200 + Set-Cookie __Secure-better-auth.session_token
GET  /api/status（带该 cookie）                → 200 {"wifi_connected":true,…}
GET  /（无会话）                                → 302 /login（浏览器 Accept: text/html）
GET  /（带会话）                                → 200，右下角出现 "marco_taylor@foxmail.com · 退出"
GET  /logout                                    → 303 /login，随后 /api/status 401
POST /login（访问码）                            → 303 + nrelay_auth，控制台照常可用
非白名单邮箱发码                                  → 403 {"error":"email_not_allowed"}
浏览器实测：登录页两步表单 → 输码 → 进入原版控制台，系统状态读到板子真实 IP
```

## 仍然欠着的

1. `session` 表不会自动清理过期行；量小可以手工 `delete from session where expiresAt < unixepoch()`。
2. 设备令牌仍编译进固件。
3. 中继桥只支持 2 个并发浏览器会话（正常够用；多人同时看聊天要扩槽位）。

# 追加：在线聊天的 WebSocket 转发（2026-11-30 下午）

## 为什么需要单独做

`/api/*` 是请求-响应，中继用 `req`/`res` 帧搬运就够了；但在线聊天是**服务端推送**：
板子在 `web_server_webim_api.c` 里把 assistant 回复 `webim_ws_broadcast_json()` 广播给
`/ws/webim` 的 WS 客户端，而固件原来的 `relay_client` 只有 `esp_http_client`，做不了 WS。
所以公网域名下聊天页能打开、能显示"在线"，但发出去的消息永远收不到回复。

## 结构

```
浏览器  wss://relay.accsci.top/ws/webim
   │  cb  会话 cookie（better-auth 或 nrelay_auth）
   ▼
Worker  └ 转给 DO ── bridgeWebSocket()
                     ├ WebSocketPair 接浏览器
                     └ 给板子发 {"type":"ws_open","id","path","auth"}
                              │
板子 firmware  relay_client.c ─┴─ 新建第二个 esp_websocket_client
                              → wss://127.0.0.1/ws/webim（钉板子自己的证书）
                              → 双向搬帧：ws_tx / ws_rx / ws_close
```

板子侧**只做下行**：浏览器发的聊天正文仍走 `POST /api/webim/send`（板子的 WS handler 只读帧就丢，
不解析内容），所以上行不依赖桥，桥只负责把板子的广播送到浏览器。

## 踩到的三个坑

1. **WS 握手也要所有者认证**。`/ws/webim` 表面上是 `httpd_register_uri_handler` 直接注册的，
   但服务器给所有 WS 路由挂了 `ws_pre_handshake_cb`，不带 `Authorization` 直接 HTTP 401：
   固件日志是 `websocket_client: esp_transport_connect() failed ... esp_ws_handshake_status_code=401`
   + `httpd_uri: ws_pre_handshake_cb failed`。修法：`ws_open` 帧带 `auth`（DO 注入 `Basic <OWNER_BASIC>`），
   固件塞进 `esp_websocket_client_config_t.headers`（原始握手头，`Authorization: Basic xxx\r\n`）。
2. **不能在 WS 事件回调里销毁自己的 client**（会死锁）。断线时只标 `stale` 并发 `ws_close`，
   真正的 `esp_websocket_client_stop/destroy` 留给 relay worker 任务，在下次 `ws_open`/`ws_close` 时回收。
3. **没完成的握手会永久占槽位**：实测第二个浏览器拿到 `busy`。加了 15 秒看门狗
   （`started_ms` + `!opened` 超时即回收），并让 `ws_open` 先回收再分配槽位。

另一个小坑：`httpd_ws_get_frame_type` 会打印 `Failed to read header byte (socket FD invalid)`——
这是浏览器关页后板子侧 socket 失效的正常告警，不影响桥的回收。

## 验收（2026-11-30 下午，全部实测）

```
node test/ws-bridge-test.mjs "只回复一句话：中继桥接测试成功。"
  → socket open → POST /api/webim/send 200 {"ok":true}
  → recv#1 {"seq":1,...,"text":"🦞 ESP-Claw is snapping on it..."}
  → recv#2 {"seq":2,...,"text":"中继桥接测试成功。"}
node test/ws-bridge-pair.mjs     → 两个并发桥都保持打开
node test/ws-bridge-reopen.mjs   → 连续开关 3 次都能再打开（槽位不泄漏）
浏览器（Edge/bsk，https://relay.accsci.top/#webim）：
  输入"用一句话回答：你通过公网中继收到了这条消息吗？" → Ctrl+Enter
  → 用户气泡 + assistant 两段回复都出现在页面上；右上角"在线"
```

截图：`tmp/relay-chat.png`。注意板子的 agent 自己不知道中继的存在（它只看到 127.0.0.1 的请求），
所以问它"走什么通道"它会答"本地 Web 通道"——这是模型的视角，不是链路事实。

## 仍然欠着的

1. 桥的并发上限是 2（`RELAY_WS_MAX_BRIDGES`），要多人同时看聊天需要扩槽位和堆栈预算。
2. 聊天的上行消息会经过 `ws_open`/`ws_rx` 计数（每帧算一次配额），长聊天建议确认 4000/天够用。

