# 文档索引

| 文档 | 用途 | 状态 |
| --- | --- | --- |
| [项目定义](project-brief.md) | 问题、目标、范围、演示故事 | 基线 v0.1 |
| [需求与验收标准](requirements.md) | 可验证功能和非功能需求 | 基线 v0.1 |
| [系统架构](architecture.md) | 组件边界、数据流、安全与故障处理 | 基线 v0.1 |
| [硬件方案](hardware.md) | 两块开发板的规格、分工、接线原则 | 待到货实测 |
| [开发路线图](roadmap.md) | 阶段、交付物、退出条件 | 基线 v0.1 |
| [比赛节点与提交清单](competition.md) | 活动要求、证据和提交检查 | 持续维护 |
| [资料来源](sources.md) | 官方链接与本地材料说明 | 持续维护 |
| [ADR-0001](decisions/0001-structured-command-boundary.md) | 结构化命令与本地执行边界 | 已接受 |
| [开发日志](devlog/2026-09-04-bootstrap.md) | 按日期记录进展与下一步 | 持续维护 |
| [四阶段验收](devlog/2026-09-12-four-stage-acceptance.md) | 多网络恢复、SSH 管理 CLI、长期记忆、原生 LAN | Nano 实机验证 |
| [管理面加固](devlog/2026-09-12-security-hardening.md) | 防自动擦除、秘密不回显、HTTPS/认证/CSRF | Nano 实机验证 |
| [网页管理与 Full Auto](devlog/2026-09-13-web-ssh-full-auto.md) | 手机管理主机/凭据/审批，一键全自动、重启保留 | Nano + 手机尺寸浏览器验证 |
| [离线 PWA 与蓝牙控制](devlog/2026-09-13-offline-ble-console.md) | 原版 Claw UI 双传输、BLE 加密管理、Agent 回传、Workers PWA | 公网发布与缓存通过；安卓真实安装待验收 |
| [Nano 云端中继](devlog/2026-11-26-nano-cloud-relay.md) | 出站 WSS 中继、边缘前端、邮箱验证码登录、在线聊天 WS 转发、模型切换、记忆索引修复 | Nano 实机 + 公网域名验证 |
| [MAX32666 点亮](devlog/2026-11-30-max32666-bringup.md) | MSDK 构建、SWD 供电坑、flash 算法栈溢出、控制台与 UART0 心跳 | MAX 实机点亮 |
| [Nano 侧 MAX 链路](devlog/2026-12-01-cap-max-nano-side.md) | `cap_max` 能力、UART 协议 v2、审批流、链路看门狗 | Nano 实机验证；MAX 排针待焊 |
| [系统框图](assets/architecture-overview.html) | 五层结构图（用户侧 / Nano / MAX / 边缘 / 局域网），PNG 同名 | 已渲染 |
| [演示视频脚本](demo-script.md) | 3 分 20 秒分镜、旁白稿、拍摄检查表 | 待录制 |
| [作品提交帖](submission-post.md) | 大赛提交帖全文草稿（物料、功能解析、使用说明、声明） | 待补照片与视频 |
| [验收与复现清单](verify.md) | 每条能力对应的可复现命令与期望输出 | 12-01 全量跑过 |

## 文档维护约定

- 明确区分“官方资料确认”“设计决定”“待实测”。
- 架构改变时同步更新 `architecture.md`，重要且难以逆转的决定新增 ADR。
- 每个开发阶段至少新增一篇开发日志，记录照片、测试结果、问题和下一步。
- 不提交包含姓名、地址、电话、订单号、密钥或设备凭据的材料。

