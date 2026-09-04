# 系统架构

## 架构目标

系统要同时满足两件事：自然语言交互足够灵活，家庭设备操作足够确定。为此，AI 的输出止于结构化意图；最终授权、设备凭据和动作执行留在家庭网络内。

## 逻辑组件

| 组件 | 主要职责 | 明确不负责 |
| --- | --- | --- |
| Web PWA | 登录、自然语言输入、状态展示、操作确认、审计查询 | 保存设备管理凭据 |
| 云端 AI Agent | 识别意图、生成计划、解释状态与结果 | 生成并直连执行任意 Shell/SSH 命令 |
| 云端消息/API 层 | 用户/设备身份、消息路由、命令关联、限流 | 绕过家庭侧策略授权 |
| Arduino Nano ESP32 | Wi-Fi、出站 TLS 会话、消息缓存、UART 网关、局域网通信 | 单独决定高风险动作是否可执行 |
| MAX32666FTHR | 确定性状态机、风险策略、实体确认、状态指示、看门狗、授权记录 | 承担通用 IP 运维或保存云端会话 |
| 本地连接器 | 设备发现、指标采集、凭据保管、白名单适配器、动作执行与结果验证 | 接受任意未注册命令 |
| 家庭设备 | NAS、Home Assistant、路由器、服务和容器 | 暴露到公网 |

## 物理与网络拓扑

```mermaid
flowchart TB
    subgraph Cloud[云端]
      UI[Web PWA]
      AG[AI Agent]
      API[认证 API / 消息路由]
      UI <--> AG
      AG <--> API
    end

    subgraph Home[家庭网络]
      N[Nano ESP32\nWi-Fi/TLS 网关]
      M[MAX32666FTHR\n安全状态机/人机交互]
      LC[本地连接器\n低权限服务]
      NAS[NAS / 家庭服务器]
      HA[Home Assistant]
      N <-- UART + CRC --> M
      N <-- HTTPS/MQTT --> LC
      LC --> NAS
      LC --> HA
    end

    API <-- 家庭侧主动建立的加密连接 --> N
```

MVP 不要求路由器端口映射。Nano ESP32 主动连接云端；局域网设备只接受本地连接器访问。

## 命令执行流程

```mermaid
sequenceDiagram
    participant U as 用户
    participant A as 云端 AI/API
    participant N as Nano ESP32
    participant M as MAX32666
    participant L as 本地连接器

    U->>A: “重启演示服务”
    A->>A: 生成并校验结构化意图
    A->>N: 带 TTL/nonce/command_id 的动作
    N->>M: 发送规范化授权请求
    M-->>N: 待确认（R1/R2）
    A-->>U: 展示影响与确认请求
    U->>A: 一次性确认
    A->>N: 确认凭证
    N->>M: 校验确认凭证
    M-->>N: 短时有效的执行许可
    N->>L: 调用白名单适配器
    L->>L: 执行并二次检查
    L-->>N: 结构化结果
    N->>M: 更新状态与审计摘要
    N-->>A: 执行结果
    A-->>U: 解释结果和后续建议
```

## MVP 命令模型

示例仅表示字段约定，不包含真实令牌：

```json
{
  "schema_version": "1.0",
  "command_id": "uuid",
  "target": "nas.demo",
  "action": "service.restart",
  "args": {
    "service": "demo-service"
  },
  "risk": "R1",
  "issued_at": "RFC3339 timestamp",
  "expires_at": "RFC3339 timestamp",
  "nonce": "random-value",
  "confirmation": {
    "type": "web",
    "token": "opaque-one-time-token"
  }
}
```

家庭侧按以下顺序失败关闭：Schema 版本、设备身份、消息完整性、时间窗口、nonce/幂等编号、目标能力、参数范围、风险级别、确认凭证。任一项不通过即拒绝且记录原因。

结果至少包含 `command_id`、`status`、`started_at`、`finished_at`、`adapter`、`verification` 和安全裁剪后的错误信息。日志不得包含密码、访问令牌或完整设备配置。

## MAX32666 状态机

```mermaid
stateDiagram-v2
    [*] --> Offline
    Offline --> Ready: 网关握手成功
    Ready --> Inspecting: R0 查询
    Ready --> PendingConfirm: R1/R2 动作
    PendingConfirm --> Authorized: 有效确认
    PendingConfirm --> Ready: 拒绝或超时
    Authorized --> Executing: 连接器接受
    Executing --> Verifying: 动作完成
    Verifying --> Ready: 验证成功
    Verifying --> Alert: 失败或超限
    Alert --> Ready: 人工确认/故障清除
    Ready --> Offline: 心跳超时
```

## 故障与保护

| 故障 | 默认行为 |
| --- | --- |
| 云端或互联网不可用 | 不执行新远程动作；本地采集继续，结果排队并设置上限 |
| Wi-Fi 断开 | Nano 指数退避重连；MAX 进入离线指示状态 |
| UART 帧损坏或丢失 | CRC 拒绝、序号检测、有限次数重传 |
| 消息重复或过期 | 按 `command_id`/`nonce` 去重，超过 TTL 直接拒绝 |
| 本地连接器不可用 | 不降级为任意 Shell；告警并等待人工处理 |
| 自动恢复连续失败 | 达到次数或冷却阈值后熔断，禁止继续自动操作 |
| MCU 重启 | 从最小持久状态恢复；未完成确认和执行许可全部作废 |

## 安全基线

- 用户身份、设备身份和动作授权分离；
- 家庭侧只开放明确命名的适配器和受约束参数；
- 设备密钥按环境隔离，仓库只提供 `.env.example` 或脱敏模板；
- 命令短时有效、一次性消费、可审计；
- R2 动作预留 MAX32666 实体按键二次确认；R3 在 MVP 中硬编码禁止；
- 对上传遥测做最小化和字段级脱敏；
- 演示服务使用隔离测试目标，避免对真实家庭数据做破坏性实验。

## 尚待锁定的工程选择

- 云端消息层使用托管 MQTT 还是 HTTPS 长轮询/WebSocket；
- 本地连接器采用 Python 还是 Go；
- MAX32666 与 Nano 之间使用 JSON Lines 还是紧凑二进制帧；
- 设备密钥的首次配网、轮换和撤销流程；
- Web PWA 与云端 Agent 的具体实现栈。

这些选择不改变“结构化命令 + 家庭侧最终授权”的边界。
