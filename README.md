# AI 家庭设备管家

面向家庭 NAS、智能路由器、家庭服务器、Home Assistant 和摄像头等数字设备的边缘运维终端。用户通过网页用自然语言查询设备状态、执行受控操作并接收异常告警；云端 AI 负责理解与规划，家庭侧负责校验、执行和留痕。

本项目已入围 **2026 DigiKey 得捷“创想生活”DIY 设计大赛**，两块开发板已到货。当前处于方案、工程初始化与硬件点亮阶段，计划在 **2026-12-13** 前完成参赛作品。

## 核心原则

- **本地凭据不出家庭网络**：NAS、路由器等设备的密钥仅由家庭侧连接器保存。
- **大模型不直接运行任意命令**：AI 只生成结构化意图，边缘策略引擎只执行白名单动作。
- **高风险操作需要确认**：更新、重启主机等操作必须经网页确认，后续可增加实体按键确认。
- **断网仍然安全**：失联时停止接收远程指令，本地监测、看门狗和告警缓存继续工作。

## 参赛物料

| 物料 | 数量 | 计划角色 |
| --- | ---: | --- |
| MAX32666FTHR# | 1 | 边缘控制、本地状态与实体交互、看门狗和安全状态机 |
| Arduino Nano ESP32 with headers（ABX00083） | 1 | Wi-Fi 网络网关、TLS 通信和局域网协议适配 |

> ABX00083 的准确产品名称是 Arduino Nano ESP32 with headers，并非 Nano Matter。该信息已由订单和 Arduino 官方资料交叉确认。

## 系统概览

```mermaid
flowchart LR
    U[手机 / Web PWA] <-- HTTPS --> C[云端 AI Agent]
    C <-- MQTT over TLS / HTTPS --> N[Arduino Nano ESP32\n家庭网络网关]
    N <-- UART 帧协议 --> M[MAX32666FTHR\n边缘控制器]
    N <-- HTTPS / MQTT --> L[本地连接器\nNAS / Home Assistant]
    L --> D[NAS / 路由器 / 服务 / 容器]
    M --> H[按键 / LED / 看门狗]
```

云端只下发带有效期和唯一编号的结构化动作。Nano ESP32 接收消息并与本地连接器通信；MAX32666 维护设备状态机、实体交互和故障保护。任何设备凭据、Shell 或 Docker Socket 都不会暴露给云端模型。

## 首个可演示版本

1. 采集一台家庭服务器的在线状态、运行时间、CPU、内存、磁盘和指定服务状态。
2. 在网页中用中文询问“NAS 还剩多少空间”“哪个服务异常”。
3. 对一个白名单测试服务执行重启，并展示确认、执行和结果反馈全过程。
4. 模拟服务停止或磁盘空间不足，完成检测、告警、限次恢复和审计记录。
5. 通过 MAX32666FTHR 的按键/LED 展示连接、告警、待确认和执行结果状态。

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

仓库目前以文档和架构基线为主，尚未选定云端模型供应商、MQTT 服务和前端技术栈。开发板已到货但尚未完成点亮测试；后续依据实测结果锁定 SDK、引脚和通信速率。

私密订单与通知 PDF 含个人信息，只保留在本地并由 `.gitignore` 排除。原始开箱照片体积较大且含设备/时间元数据，也暂不纳入 Git；发布前应选择、旋转、压缩并清除元数据，再把公开版本放入 `docs/assets/`。
