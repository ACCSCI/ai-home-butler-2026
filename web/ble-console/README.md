# 原版 Claw UI：Wi-Fi / BLE / 离线 PWA

发布地址：https://nano-claw-console.nonesimple.workers.dev/ 。部署使用 Wrangler 4.131.1；具体版本及验收记录见项目开发日志。安卓真实安装／蓝牙连接仍需手机验收。

唯一前端源码是 `firmware/esp-claw/application/edge_agent/components/http_server/frontend_source`，保留原版 SolidJS 布局、导航和页面。此目录仅保存 BLE 协议库、PWA 资源及 Workers 打包部署脚本；旧独立精简页面已撤掉。无云端代理，板子凭据不上传云端。Markdown 库沿用原版锁定版本及 SRI，打包时校验后放入本地资源。

## 首次使用

1. Nano 编译启用 `CONFIG_APP_BLE_OWNER`。只更新 app，不擦 NVS／DATA／分区表。
2. 在项目根运行 `tmp/idf554-python/Scripts/python.exe scripts/ble-owner-client.py --provision --port COM3`。脚本生成或复用忽略目录 `private/ble-owner.json`，经 USB 导入，再重启。不会打印密钥。
3. 先在原版前端目录运行 `npm run typecheck`、`npm run build`，再在此目录运行 `npm run build`，生成 Workers `dist/` 和板载 PWA gzip 资源；随后编译固件。只上传 `dist/` 白名单及静态 Worker；使用 `npx wrangler deploy` 发布，不上传私有文件或调试报告。
4. 安卓 Chrome 首次联网打开该地址，等待“离线界面已缓存”，可添加到主屏幕。在原版“连接设备”中输入私有文件的 `owner_key_hex`，可选记住授权，选择 Nano-Claw。
5. 关闭手机 Wi-Fi 和移动数据，保持蓝牙开启，重新打开控制台再连接。Nano 仍可保持家中 Wi-Fi，执行云端 Agent 和 LAN SSH。

开发测试：在此目录运行 `npx wrangler dev --ip 127.0.0.1 --port 8787`，访问 `http://127.0.0.1:8787/`。安卓可在用户启用 USB 调试并授权电脑后用 `adb reverse tcp:8787 tcp:8787` 测试 localhost。普通 LAN HTTP、自签名证书点击继续、file:// 均不是可靠 PWA 安装方式。

## 安全与限制

板载原版界面位于 `https://<Nano IP>/`，与 Workers 的 HTML 字节相同，旧 `/ble/` 跳转到 `/`。Wi-Fi 同源访问使用完整板端接口；云端界面可用附近 BLE，也可导航至板端 HTTPS 地址，但不会跨源转发凭据或放松 CSRF。IP 访问不等于满足离线安装条件；手机需真正信任证书且 IP 在 SAN 中。不同来源缓存与授权不自动共享。

- 缓存严格白名单，仅包含界面文件，不包含任何设备 API 响应、Wi-Fi 密码、SSH 凭据。
- 独立 256-bit 随机 PSK + HKDF-SHA256 + 双向 AES-256-GCM；每连接随机盐，严格递增序号，错误密钥、篡改和重放关闭连接。协议细节见 `protocol.js` 与板端 `ble_owner.c`。
- 所有者密钥不是用户密码，不能用短密码替代。BLE 默认广播服务身份，但不广播秘密。应用层加密不依赖操作系统蓝牙配对。
- 可选保存的 CryptoKey 不可导出，但同源脚本仍能调用它。HTTPS 托管账户和来源必须可信。NVS 没有物理加密；本协议没有前向保密或独立安全审计，不能宣称生产级安全。
- 一次一个 BLE 连接、一次一个请求，20 字节兼容分片；大快照比 Wi-Fi 慢。错误后断开，不自动重试管理写操作。5 分钟不活动断开；未认证连接 30 秒超时。
- 所有者可通过 USB 重新导入新密钥并重启撤销旧手机；脚本默认复用现有文件，不擅自轮换。手机“忘记”仅删除本机保存授权。
- Full Auto 仍受已启用主机和主机指纹约束；蓝牙不是授权旁路。
- BLE 聊天显示最新一条回复（最多 8191 UTF-8 字节），完整会话仍由原 Agent 内存／文件系统机制管理。断线前消息可能已执行，重新连接后先查结果，不自动重发。
- 同一套页面不等于传输能力相同：BLE 接通状态、STA 扫描配网、SSH 管理及文字聊天；文件／附件、模型／记忆等设置、AP／时区、重启仍需 Wi-Fi，页面明确标注或禁用。Wi-Fi 密码留空仅保留当前同名网络密码，不会给新 SSID 复用旧密码。
- PWA 更新等待旧页面全部关闭后激活，不中断操作；打包根据资源内容自动生成缓存版本。只缓存静态白名单，支持原版 `#status` / `#webim` 等哈希路由；缓存可能被浏览器清理。

## 检查

`npm run check` 与 `npm test`：JS 语法、协议独立加密互通、分片边界与异常。

板端验收脚本：`scripts/ble-owner-client.py --inspect ubuntu-inspect --exercise-mode --chat --report private/ble-acceptance-unique.json`。只在没有用户任务执行时运行；暂时切换 Full Auto，并在 finally 恢复。实际安卓离线与 Web Bluetooth 验收仍需真实手机。
