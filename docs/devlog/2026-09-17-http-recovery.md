# 板载网页请求超时与加载恢复

用户反馈基本设置停在“加载中”，控制台出现 manifest 401、capabilities/SSH 请求超时，以及匿名脚本 `reportAllChanges/startTime` 异常。

## 定位与边界

- 同机带认证、验证证书的只读请求返回 200：status 0.73 秒、capabilities/SSH 0.11 秒。证明检查时设备在线，不证明此前没有短暂超时。
- HTTPS 同时连接上限为 4，原前端有并行 API、无总超时。连接竞争是风险点；没有取得足够证据将所有浏览器超时唯一归因于连接数，本轮没有增加 TLS socket 上限。
- 基本设置的 SecretSettings 使用 createResource 并参与外层 Suspense；秘密状态请求可能阻塞整个页面。改为展开时独立加载、局部错误提示。
- manifest 链接增加 `crossorigin="use-credentials"`，保留板端认证。隔离浏览器的 HTTP 凭据配置会影响复现，不能把测试工具注入认证得到的 200 当作原生 manifest 401 的完整复现。
- 当前构建中无 `reportAllChanges` 或 `.startTime` 引用，隔离浏览器未复现匿名脚本错误。未屏蔽异常或声称修复未知来源的脚本。

## 修复

- 管理 JSON API 在单页面内串行，排队、CSRF 获取和响应体读取共用 20 秒期限；取消/超时/失败都不自动重发写操作。
- 连接切换后，排队的旧请求拒绝执行；写操作获取 CSRF 后再次核对连接。
- 基本设置加载失败提供手动重新加载，加载中或首次配置尚未加载时禁止保存；不因一次保存失败永久禁用保存按钮。错误边界提供页面重试。
- 保留原版深色 Claw UI、BLE、PWA 和安全权限，不改模型或服务器配置。
- 构建解析器试图更新 LVGL/mDNS，下载受阻。固定到前次验收的 9.5.0 / 1.12.0，87 项依赖日志对比版本变化为 0。

## 验证

- 前端 typecheck/build 通过；新增 `frontend_source/tests/request-queue.test.mjs` 的 5 项测试通过：串行、超时恢复、不重发、排队取消、排队期限。
- BLE/PWA 现有 5 项自动测试及 check 通过。
- 本地浏览器故意中断配置请求后，基本设置仍可显示；恢复模拟响应后点击重新加载成功。20 秒挂起请求实际触发超时提示；测试数据不写入板子。
- 中英文档行对齐 0 错误/0 警告，88 页构建通过。
- Workers 最终版本 `314af75c-90fc-400a-806f-76554847e41b`，7 资源与构建逐字节一致，CSP 和私有路径保护通过；本轮初版公网缓存后断网打开哈希路由成功，最终版保留相同缓存机制。

## 备份与刷写

- 前版应用备份：`private/backups/nano-pre-http-recovery-app-20260917.bin`，SHA-256 `e8b079dc64abaa13faa94c5c5259fefb47f76a87a0c6b72ff3ad62951ce6d552`。
- NVS 只读备份：`private/backups/nano-pre-http-recovery-nvs-20260917.bin`，24,576 bytes，SHA-256 `e085ff8b8549f2a7dbae3bbbb391b84a73223588913603812fee6c53dc8be55a`。
- 只允许应用地址 `0x20000` 写入，不使用完整 flash_args，不写分区表/SYSTEM/DATA/NVS，不烧 eFuse。
- 最终固件构建成功，3,018,928 bytes，SHA-256 `18e424b3536accec359087daf110ed23d6d8eb118a1fb8c2ff314940c892cf1e`。只写 `0x20000`，写后校验成功；日志 `tmp/http-recovery-build-final.log` / `tmp/http-recovery-flash.log`。
- `scripts/http-recovery-test.py` 全部通过：7 资源与公网构建一致；3 轮 status/capabilities/SSH/config GET 为 200，0.03–0.22 秒；2 主机配置/1 凭据/Full Auto OFF 保留；未认证请求拒绝、密码不回显。
- 最终固件 `web-security-test.py` 全部通过，包括 16 路由认证、HTTPS、CSRF/Origin、秘密留空/清除保护、WebSocket 升级前认证、STA 后关闭 AP。仅清除原本为空的临时测试字段，未变更实际凭据。
- 浏览器真实板载回归：第一次连接检测发生超时，手动“重试板载 Wi-Fi”恢复；随后主机页面、基本设置切换及重新打开页面均成功，manifest 200，无匿名 startTime 异常。首次检测仍是既有 5 秒期限，不能宣称所有瞬时网络问题已消失。截图 `tmp/http-recovery-board-final.png`。
