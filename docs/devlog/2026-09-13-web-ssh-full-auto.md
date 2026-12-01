# Nano 网页主机、凭据、审批与 Full Auto

## 使用入口与范围

打开板载 HTTPS 网页的「主机与自动化」（`/#ssh`），沿用现有所有者认证。
不新增 PC 后台或 MCP。模型推理仍走云端，SSH 和配置管理在 Nano。

- Full Auto：一个明确标注风险的按钮开启，不逐条弹窗审批；覆盖全部已启用、已配置凭据和固定指纹的 SSH 主机，包括原 `inspect` 主机。
- 开关单独保存在 NVS，重启保留，不改写每台主机的 `inspect / approve / exec` 策略；关闭恢复这些原策略，而不是强制所有主机改为审批。
- 停用主机、未知主机和主机指纹不匹配仍被拒绝。扫描发现不授予管理权限。
- 切换模式使旧审批失效，不批量重放；不取消已发往远端的命令。SSH 正忙时管理操作返回 busy，需要任务完成后操作。
- 这里的「全场景」指已接入工具/主机不再逐次审批，不代表实现了尚未开发的协议、离线模型或完整 Linux 环境，也不开放板端擦除/eFuse 权限。
- 初始默认按主机策略；功能验收会临时切换模式，再恢复验收前状态。

## 网页管理

- 最多 8 主机、8 凭据；主机增改删/停用、凭据引用、固定只读连接/磁盘检查。
- LAN 选择器读取 `lan-inventory.json` 缓存，选择后仅填地址。当前不从这个页面直接触发全网扫描，可先让 Agent 扫描。
- 指纹探测只做 TCP/SSH 握手，不登录、不发送凭据。使用 ECDSA P-256 SHA256 hex，用户应通过设备可信控制台等独立核验，再明确保存信任。
- 凭据支持现有密码和 PEM 私钥格式；不增加 SSH 库本身未支持的密钥算法。用户名仍是主机字段，便于同一凭据用于不同主机用户名。
- 秘密只写不回显，同类型留空保留，切换认证类型必须提供对应新秘密。浏览器不持久化新秘密，保存尝试后清空输入。
- 引用中的凭据不能删；删除要求明确确认。配置写入带版本检查，防止旧页面覆盖新配置。
- NVS 凭据仍未加密；未改电脑凭据、不启用 Secure Boot、不烧写 eFuse。所有者网页并不是对板端任意恶意代码的隔离沙箱。

## 审批和执行

只保留一个有效待审批请求：新不同命令不会覆盖它，会返回 `another_approval_pending`。
审批绑定主机和完整命令，120 秒有效。网页「批准并执行一次」启动独立工作任务，结果放在最近网页任务中。
同一个审批 ID 重复批准不会再次执行；Agent 可调用 `sshctl result REQUEST_ID` 取结果，不应重新发送 exec。
最近网页任务结果只保留一个，存于 RAM；被新任务替换或板子重启后不可查询，重启不重放。
网络超时不代表远端没有执行；任意远端命令不是沙箱，不能保证逃逸的后台进程被终止。
审批结果可由 Agent 查询，但尚未增加自动唤醒原聊天并推送总结的事件。

## API 与实现

`GET /api/ssh` 返回模式、版本、脱敏主机/凭据元数据、待办、最近网页任务和最近 16 项审计。
`POST /api/ssh` 必须认证并提供 CSRF token，操作为：

- `mode`：`revision`, `full_auto`。
- `host-save / credential-save`：`revision`, `id`, `value`；新主机或地址/端口/指纹变化还需 `confirm_trust`。
- `host-delete / credential-delete`：`revision`, `id`, `confirm`。
- `probe`：`address`, `port`；`inspect`：`id`, `inspection`。
- `approve / reject`：`request_id`。

管理入口不是 Agent/Lua 能力；Agent 仍只有 `ssh_cli` 的既有执行路径，并新增只读 `mode`、`result ID`。
CLI 和 HTTPS 共用一个管理器、NVS 库及互斥锁。工作任务串行执行 SSH；API 忙时返回 409，不在 HTTPS 任务内等待 SSH 网络 I/O。
USB 管理入口保留用于恢复。修改主机/凭据会使待办失效。

## 构建与验收

前端执行 `npm run typecheck` 和 `npm run build`；当前 pnpm 环境提示空 workspace packages，使用同一 package scripts 的 npm 入口。
中英文文档对齐通过（0 错误/0 警告），加入本地 D2 路径后 88 页文档构建通过。
只读备份 NVS：`private/backups/nano-pre-ssh-web-nvs-20260913.bin`，24576 字节，SHA256 `2e52157976430fb99ccb228225e08dbaa48f21ac5e75f27cd4cf600f8cfb5b78`。
备份脚本兼容 esptool 4.x/5.x 的只读命令常量，不改变协议或读范围。
刷机限定 `0x20000 edge_agent.bin`，不使用包含文件系统镜像的 `flash_args`。

新增验收入口：`scripts/ssh-web-test.py`。只在已授权 Ubuntu 执行无副作用命令，使用临时主机/凭据并在 finally 清理、恢复原配置和模式。不修改 Ubuntu 文件/服务。
实机第一轮全部通过：认证/CSRF/Origin、只写凭据和留空保留、旧版本拒绝、指纹信任确认、引用凭据拒删、Full Auto 越过原只读策略、停用/错误指纹仍拒绝、关闭恢复原策略、网页审批只执行一次、Agent 查询结果、拒绝和模式变化使待办失效、只握手探测、硬件重启保留 Full Auto 且不重放任务。临时对象已清理，原主机/凭据和模式恢复。

最终帮助修正版应用再次通过完整 `ssh-web-test.py` 与 `web-security-test.py`。回归日志为 `tmp/ssh-web-acceptance-final.log`、`tmp/ssh-web-security-final.log`；交付时 Full Auto 关闭，两个原主机配置和原凭据保留，等待所有者在手机上按需开启。未做真实断电、120 秒自然到期全矩阵、长期压力测试或远端破坏性操作验证。

手机尺寸浏览器（390×844）验证一键开启/关闭、既有凭据密码不回显且留空保存成功、网页点击批准后自动出现 `minishark` 结果。截图保存在被忽略的 `private/ssh-web-mobile-*.png`；没有修改系统或用户浏览器的证书信任。

真实 MiniMax Agent 验收发现旧帮助漏列 `mode` 且工具说明容易让模型省略 `sshctl` 前缀，已补齐帮助并明确完整 `command_line` 示例。最终 Agent 用两次 `ssh_cli` 调用（`sshctl mode`、`sshctl exec ubuntu-inspect "hostname"`），18.19 秒报告 Full Auto 为 true、主机名 minishark、指纹验证成功，无审批、无超时/崩溃。测试后恢复 Full Auto 关闭。

最终应用大小 `0x2ad000`，5 MiB 应用分区剩余 46%；SHA256 `8a49f11c7556ec3bccb55fdb402b5c17ea6f8baa6c97145f575da18483627f23`，只写应用并校验成功。报告为 `private/ssh-web-acceptance.json` 和 `private/ssh-web-agent-acceptance.json`；改动尚未提交 Git。

## DHCP 地址变化处理

本轮路由器把 Nano 的地址从 `.108` 改为 `192.168.10.103`，不是固件断网。通过 USB `wifi --status` 确认新地址；新增 `web-security-provision.py certificate-ip --ip ADDRESS`，先备份旧所有者 JSON，再在原证书 SAN 上加入新地址，保留 TLS 私钥、管理员密码和 AP 密码，证书仍为 CA:false。
已导入并重启，当前入口为 `https://192.168.10.103/?lang=zh-cn#ssh`。API 验收使用更新后的本地证书严格验证 TLS；原 `.108` SAN 仍保留。安全回归脚本从所有者文件读取地址，不再写死 `.108`。今后 DHCP 再变化仍需重新确认地址并更新证书；此改动不等于实现了 mDNS 或公网访问。
