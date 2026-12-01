# MiniMax + Nano ESP32 Agent 实机验证

## 结论

已验证板端 Agent 的完整工具调用闭环：Nano 直连 MiniMax 获得模型决策，在板上执行工具，再把实际结果交给模型汇总。Lua 脚本在 Nano 上执行，SSH Shell 命令在被管理的 Ubuntu 上执行，电脑仅用于配置、烧录和采集测试证据，不运行这个 Agent 循环。

因此，“ESP32 不能运行完整 Linux，所以不能管理局域网服务器”的旧判断不成立。但这不等于 ESP32 本地已经有 Bash、grep、Python 或通用 Linux 软件环境，也不等于所有运维功能、安全机制、子 Agent、公网访问都已验收。

## MiniMax 接入

- 模型：`MiniMax-M3`。
- ESP-Claw backend：`anthropic_compatible`。
- 板端 Base URL：`https://api.minimax.cn/anthropic/v1`。
- 最终请求：`https://api.minimax.cn/anthropic/v1/messages`；`x-api-key` 鉴权。
- 最大输出 2048 tokens、单次模型请求超时 60000ms、工具支持开启、视觉支持暂未开启。
- MiniMax CLI 预检和直接接口预检均成功；板端自行请求并完成多轮工具调用。

官方 [Token Plan 快速接入](https://platform.minimax.cn/docs/token-plan/quickstart) 使用 SDK Base URL `https://api.minimax.cn/anthropic`。SDK 会加入版本路径，而当前 ESP-Claw 后端只追加 `/messages`，故板端必须保留 `/v1`。首次遗漏版本路径返回 404，修正配置后成功。兼容协议和多轮工具要求见 [MiniMax Anthropic 接口文档](https://platform.minimax.cn/docs/api-reference/text-anthropic-api)。

密钥保存在 Git 忽略的 `private/minimax-config.json` 和板上配置中，不在源码、报告或 Agent 提示词里。初次配置通过板载配置 API 完成，保留其他配置；这仍是开发环境的明文配置链路/存储，不能当作生产凭据保护方案。

## 实际 Agent 调用证据

| 测试 | 模型自行选择的工具 | 实际结果 |
| --- | --- | --- |
| Ubuntu + 板端网络巡检 | `ssh_inspect` ×2、`get_system_info` ×1 | 约 11.53 秒完成；读到主机名、磁盘和板端 IP/掩码/网关 |
| 自己编写并运行脚本 | `write_file`、`lua_run_script` | 约 8.91 秒完成，实际打印 `LUA_PROBE_OK sum_1_to_37_of_i_squared=17575` |
| Bash/grep/网络查询 | `ssh_inspect` ×1、`ssh_exec` ×6 | 约 45.44 秒完成，取得 Shell、接口、路由、邻居表和 TCP 监听信息 |

Lua 文件实际保存在板上 `/fatfs/scripts/lua_probe_sum37_8f3a.lua`，测试后从板载文件接口再次读取，内容为：

```lua
-- lua_probe_sum37_8f3a.lua
local s = 0
for i = 1, 37 do
    s = s + i * i
end
print("LUA_PROBE_OK sum_1_to_37_of_i_squared=" .. s)
```

串口同时记录了 `write_file ... err=ESP_OK`、`lua_run_script ... err=ESP_OK` 和上述实际打印，不只依赖模型声称执行过。

## 网络查询结果与限制

- Nano：`192.168.10.108`，掩码 `255.255.255.0`，网关 `192.168.10.1`。
- Ubuntu：`minishark`，Wi-Fi 地址 `192.168.10.107/24`，默认网关 `192.168.10.1`。
- 模型通过实际命令读取 `/24`，没有将扫描网段写死在固件或提示词中。
- 观察到 Docker 桥接网络 `172.17.0.0/16`、`172.18.0.0/16` 和 Tailscale 接口，不应混同于物理 LAN。
- Ubuntu 邻居表在本轮显示物理 LAN 的 `.1`、`.102`、`.105`、`.108`，以及容器邻居；邻居缓存不代表完整资产清单。
- `bash -c` 与 `printf ... | grep -c ...` 的组合成功执行，表明不是仅能选择四条预设巡检命令。
- 查询 `ip -br addr`、`ip -o addr show`、`ip -o route show`、`ip neigh`、`ss -tln`、`ss -tlnp` 等。没有主动扫描全网段，没有安装包、提权、修改服务器文件或服务配置。

这轮局域网信息是经 Ubuntu 查询得到；ESP32 原生主动发现全网设备的工具仍未实现，不能把这次 SSH 查询宣传成板端原生 Nmap 或完整资产扫描。

## 通用 SSH 工具边界

- 新增 `ssh_exec(command)`；目标与凭据仍来自 USB 下发的本地配置，模型不能通过工具参数指定任意另一台主机或替换密钥。
- 默认关闭；实测未启用时返回 `ssh_exec_disabled`。根据用户本轮请求，在指定 Ubuntu 配置上启用 `allow_exec=true`，再次测试成功。
- 仅根 Agent 可调用。命令上限 2048 字节，远端使用 GNU `timeout`/`sh` 包装，通常 10 秒超时、2 秒强制结束宽限，本地截止时间 15 秒。
- 它不是只读沙箱，启用后具有该 SSH 账号的权限。提示词明确要求本轮只读、不 sudo、不写文件、不改服务、不查看秘密、不扫描外网；高风险操作仍需要明确授权，后续应实现真正的审批/权限隔离。
- 返回分别包含 stdout、stderr、退出码和截断标记。`ok` 表示 SSH 调用层成功，判断命令成功还必须看退出码。
- 超时不能保证自行脱离进程组的后台进程已停止。当前没有交互式终端、密钥认证、多目标凭据 UI 或完整审计产品。

## 发现的问题

1. USB 控制台一次发送较长数据会丢失尾部：失败测试只记录前 256 字节，连提交换行都未收到。改为每 48 字节间隔 20ms 发送后，同一较长 Lua 提示词成功执行。此前配置命令的 JSON 解析异常也与未完整传输相符，不能据此认定模型不支持配置或 Lua。
2. 单轮 `ask_once` 测试中，模型尝试 `spawn_agent`，因缺少 parent session_id 返回错误，随后由根 Agent 自行继续；本轮不能声称子 Agent 已通过验证。
3. 模型汇报有不准确之处：它说没有查看 `ss -p`，而工具调用日志实际包含 `ss -tlnp`；仅查询默认路由表也不足以断言没有策略路由。最终结论应基于命令和结果复核，不能照抄模型的安全评估。
4. 端口监听不等于公网可达，仅凭端口号不能确认服务身份。本轮未验证路由器转发、防火墙或外网可达性。

## 最终回归

- `ssh_exec` 标准输出/错误输出分流、非零退出码测试通过：分别返回 `STDOUT`、`STDERR` 和退出码 7，约 2.95 秒。
- `seq 1 5000` 大输出测试通过：退出码 0，`truncated=true`，约 2.66 秒。
- `sleep 20` 截止时间测试通过：约 11.98 秒返回退出码 124。以上耗时包含 USB 命令传输和采集，不是纯远端执行耗时。
- 固件编译成功并完成应用镜像烧录/摘要校验；应用大小 `0x29d5c0`，5MiB 分区剩余 48%。更新应用后 Lua 和通用 SSH 的模型测试均成功，配置得以保留。
- 两个 Python 测试脚本语法检查通过；中英文文档对齐检查 0 错误/0 警告，文档构建成功生成 88 页。
- 完成全部测试后，板载 Web HTTP 状态为 200；两个私密配置均由 Git 忽略。长期稳定性、生产安全与公网访问仍未验收。

## 复用与证据位置

从项目根目录使用本机 `tmp/idf554-python/Scripts/python.exe`：

```text
scripts/minimax-board-test.py preflight
scripts/minimax-board-test.py configure-http
scripts/minimax-board-test.py ask --prompt-file private/minimax-inspect-prompt.txt --label inspect
scripts/minimax-board-test.py ask --prompt-file private/minimax-lua-prompt.txt --label lua
scripts/minimax-board-test.py ask --prompt-file private/minimax-shell-prompt.txt --label shell
scripts/ssh-board-test.py provision
scripts/ssh-board-test.py exec-check
scripts/ssh-board-test.py exec-tests
```

`configure-http` 保存后需重启板子。重新运行 Lua 测试会按提示词创建新的脚本；现有测试脚本保留，未删除。串口采集文件和结构化结果位于 `private/minimax-*-serial.log`、`private/minimax-*-result.json`，不进入 Git。日志保留用于复核，报告不包含模型内部推理内容或用户密钥。
