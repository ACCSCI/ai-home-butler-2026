# Nano relay

把板子的原版 Web 界面暴露到公网，**不需要在板子上开任何入站端口，也不需要公网 IP**。
板子主动拨出一条 WebSocket；手机/电脑访问 Worker，Worker 把请求沿这条长连接转发给板子，再把板子的真实响应原样返回。

```
手机 / 电脑 ──https──► relay.accsci.top   (Cloudflare 边缘，真证书)
                          └─ Worker + Durable Object（每设备一条长连接 + 配额账本）
                               ▲
                               │ wss（板子主动拨出，位置无关）
                          Nano ESP32
```

## 为什么不用 Cloudflare Tunnel

`cloudflared` 是 Go 二进制，需要完整 Linux 用户态和 QUIC/HTTP2 栈，ESP32 跑不了。
本方案用同一个思路（出站连接 + 云端中继），但协议是我们自己的、只有几十行固件代码。

## 路由

| 路由 | 用途 | 认证 |
|---|---|---|
| `GET /healthz` | 中继存活检查 | 无 |
| `GET /device/<id>/ws?token=<DEVICE_TOKEN>` | 板子拨入的 WebSocket | 设备令牌 |
| `GET/POST /login` | 登录页（验证码 + 访问码兜底） | 无 |
| `GET /logout` | 清掉两种会话 cookie | 无 |
| `POST /api/auth/*` | better-auth 端点（发码、校验、会话） | 无（发码限 `ALLOWED_EMAIL`） |
| `GET /__relay/info` | 在线状态、当日用量 | 会话或 `Bearer <OWNER_TOKEN>` |
| `/api/*` | 转发给板子的 HTTP API | 会话；板子凭据由中继注入 |
| `/ws/*`（带 `Upgrade: websocket`） | 板子的 WebSocket 通道（在线聊天）的透传桥 | 会话；握手凭据由中继注入 |
| 其他路径 | 边缘直接分发的板子前端（`public/`） | 会话 |

前端放在边缘、API 转发给板子，是架构文档原本的设计。原因：板子的静态资源是 gzip 的，
而 Cloudflare 会剥掉 Worker 设置的 `Content-Encoding`，字节级透传过去浏览器只会显示乱码。

**中继不是后门**：它不解析板子的业务接口，只搬运字节；板子的所有者登录（HTTP Basic + CSRF）原样生效。

## 线协议

文本帧，一帧一个 JSON：

```jsonc
// relay -> device
{"type":"req","id":"...","method":"GET","path":"/api/status","headers":{...},"body":"","body_b64":false}
// device -> relay
{"type":"res","id":"...","status":200,"headers":{"content-type":"..."},"body":"...","body_b64":false}
// device -> relay
{"type":"hello","fw":"..."}   // relay 回 {"type":"ready","quota_limit":2000}
{"type":"ping"}               // relay 回 {"type":"pong","ts":...}
```

二进制响应（图片、`index.html.gz`）用 `body_b64: true` 走 base64。

板子自己的 WebSocket（`/ws/webim`，在线聊天的下行推送）走另一组帧，由 DO 的 `bridgeWebSocket()` 接：

```jsonc
// relay -> device
{"type":"ws_open","id":"ws-...","path":"/ws/webim","auth":"Basic <OWNER_BASIC>"}
// device -> relay
{"type":"ws_open_ok","id":"ws-..."}
{"type":"ws_open_err","id":"ws-...","error":"connect_failed|busy|open_timeout|socket_error"}
{"type":"ws_rx","id":"ws-...","data":"...","binary":false}
{"type":"ws_close","id":"ws-..."}
// relay -> device
{"type":"ws_tx","id":"ws-...","data":"...","binary":false}
{"type":"ws_close","id":"ws-..."}
```

固件收到 `ws_open` 后，用第二个 `esp_websocket_client` 连 `wss://127.0.0.1<path>`（钉板子自己的证书），
把浏览器的帧搬进去、把板子的帧搬出来；最多 2 个并发桥，握手 8 秒（DO）/15 秒（固件看门狗）超时。

**坑**：板子的 `/ws/webim` 虽然是用 `httpd_register_uri_handler` 注册的，但握手仍然经过
`ws_pre_handshake_cb` 的所有者认证——不带 `Authorization` 会得到 HTTP 401
（固件日志 `Sec-WebSocket-Accept not found` / `ws_pre_handshake_cb failed`）。所以 `ws_open` 里必须带
`auth`，固件把它当作 `esp_websocket_client_config_t.headers` 的原始握手头。

**坑**：桥的槽位只在 relay worker 任务里回收（在事件回调里 `esp_websocket_client_destroy` 自己会死锁）。
断线时先发 `ws_close` 并标 stale，下次 `ws_open`/`ws_close` 时再销毁；另有 15 秒看门狗，
防止一次没完成的握手永久占住槽位（表现为第二个浏览器拿到 `busy`）。

## 配额

- 每设备每天 `DAILY_MSG_LIMIT` 条消息（默认 2000），超了回 `{"type":"quota"}` 并以 1013 关闭连接
- 目的：一块板子的 bug 或重连风暴烧不掉整个账户的额度
- 计数按 UTC 自然日，存在 DO 的 SQLite 存储里

按 30 秒心跳计算，单板每天 2,880 帧——所以默认 2000 的限额偏紧，正式使用建议调到 4000 或把心跳放到 60 秒。

## 部署

```powershell
cd web/relay
npx wrangler secret bulk .secrets.json   # DEVICE_TOKEN / OWNER_TOKEN / DAILY_MSG_LIMIT
npx wrangler deploy
```

自定义域名写在 `wrangler.jsonc` 的 `routes` 里（`custom_domain: true`）。
**不要用 `*.workers.dev`**：国内网络屏蔽该域名，板子连不上。

## 本地验证

```powershell
npx wrangler dev --port 8787 --local        # 本地实例，读 .dev.vars
node test/fake-device.mjs http://127.0.0.1:8787 <DEVICE_TOKEN>
curl -H "Authorization: Bearer <OWNER_TOKEN>" http://127.0.0.1:8787/__relay/info
```

在线聊天的端到端验证（打生产域名，读 `private/relay-secrets.json` 里的 `access_key` 造会话 cookie）：

```powershell
node test/ws-bridge-test.mjs "你好"   # 建桥 → 发一条 chat → 等板子的 assistant 帧回来
node test/ws-bridge-pair.mjs          # 两个浏览器同时连（验证 2 个槽位都可用）
node test/ws-bridge-reopen.mjs        # 反复开关，验证槽位不泄漏
```

## 访问控制（四层）

| 层 | 作用 | 凭据 |
|---|---|---|
| 邮箱验证码 | 默认登录方式：邮箱收 6 位码换会话 | better-auth + D1；只有 `ALLOWED_EMAIL` 能收码 |
| 边缘访问码 | 兜底登录：邮件发不出去时仍能进 | `ACCESS_KEY`，登录后发 7 天有效的签名 cookie |
| 设备令牌 | 只有持令牌的板子能接入 | `DEVICE_TOKEN` |
| 板子所有者认证 | 板子自己的 HTTP Basic + CSRF | 板子上的所有者账号 |

登录流程：浏览器打开 `/` → 跳 `/login` → 填邮箱 → 收验证码 → `POST /api/auth/sign-in/email-otp`
→ better-auth 发 `__Secure-better-auth.session_token`（HttpOnly/Secure/7 天）→ 回 `/`。
`/login` 页面底部还有“使用访问码登录”，走老的 `POST /login` → `nrelay_auth` cookie。
右下角有一个边缘注入的会话角标（邮箱 · 退出），`/logout` 会同时清掉两种 cookie。
命令行客户端用 `Authorization: Bearer <OWNER_TOKEN>` 直接跳过登录页。

## 邮箱验证码登录（better-auth + D1 + Cloudflare Email）

板子和中继都不需要外部邮件服务：Cloudflare Email Sending 是 zone 级绑定。

一次性初始化：

```powershell
# 1) zone 加 Email Sending 绑定（wrangler.jsonc 的 send_email）
# 2) 建库并建表
npx wrangler d1 create nano-relay-auth          # 把 database_id 填回 wrangler.jsonc
npx wrangler d1 execute nano-relay-auth --remote --file schema.sql
# 3) 上传密钥
npx wrangler secret put BETTER_AUTH_SECRET      # openssl rand -base64 32
npx wrangler secret put ALLOWED_EMAIL           # 唯一允许登录的邮箱
```

`wrangler.jsonc` 需要 `compatibility_flags: ["nodejs_compat"]`，better-auth 依赖 Node 兼容层。

**踩过的坑：`database:` 不能直接传 drizzle 实例。**
`betterAuth({ database: drizzle(env.AUTH_DB) })` 会被当成 Kysely dialect，报
`TypeError: dialect.createDriver is not a function at new Kysely`。正确写法是显式包一层：

```js
import { drizzleAdapter } from 'better-auth/adapters/drizzle';
import * as schema from './dbschema.js';
const db = drizzle(env.AUTH_DB, { schema });
betterAuth({ database: drizzleAdapter(db, { provider: 'sqlite', schema }), ... });
```

`src/dbschema.js` 的列名要和 `schema.sql` 一一对应（camelCase + `mode: 'timestamp'`，秒级）。
会话默认 7 天，验证码 10 分钟、3 次尝试；验证码明文存在 `verification` 表，`expiresAt` 过后当作无效。

排查用：

```powershell
npx wrangler d1 execute nano-relay-auth --remote --command "select identifier, expiresAt from verification"
npx wrangler tail nano-relay                       # 看 /api/auth/* 的 500 细节
```


