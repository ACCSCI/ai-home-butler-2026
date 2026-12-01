from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/docx/2026_DigiKey_AI家庭设备管家_进度分享贴.docx'
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin = sec.bottom_margin = Inches(.75)
sec.left_margin = sec.right_margin = Inches(.8)
for name in ['Normal', 'Title', 'Subtitle', 'Heading 1', 'Heading 2']:
    st = doc.styles[name]
    st.font.name = 'Microsoft YaHei'
    st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '微软雅黑')
    st.font.color.rgb = RGBColor(0, 0, 0)
normal = doc.styles['Normal']
normal.font.size = Pt(11)
normal.paragraph_format.line_spacing = 1.3
normal.paragraph_format.space_after = Pt(7)
normal.paragraph_format.widow_control = True
doc.styles['Title'].font.size = Pt(21)
doc.styles['Title'].font.bold = True
doc.styles['Title'].paragraph_format.space_after = Pt(8)
doc.styles['Subtitle'].font.size = Pt(12)
for name in ['Heading 1', 'Heading 2']:
    st = doc.styles[name]
    st.font.size = Pt(14 if name == 'Heading 1' else 12)
    st.font.bold = True
    st.paragraph_format.space_before = Pt(13)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.keep_with_next = True

def p(text):
    return doc.add_paragraph(text)

def h(text):
    return doc.add_heading(text, level=1)

def code(text):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        para = doc.add_paragraph()
        para.paragraph_format.left_indent = Inches(.15)
        para.paragraph_format.space_after = Pt(0 if i < len(lines)-1 else 7)
        para.paragraph_format.line_spacing = 1.1
        para.paragraph_format.keep_with_next = i < len(lines)-1
        r = para.add_run(line)
        r.font.name = 'Consolas'
        r.font.size = Pt(10.5)

doc.add_paragraph('【2026 DigiKey得捷大赛】\nAI家庭设备管家进度分享', 'Title')
doc.add_paragraph('Nano ESP32 板端 Agent 与局域网服务器管理实测', 'Subtitle')
p('这次更新一下“AI家庭设备管家”的开发进度。目前已经在 Arduino Nano ESP32（ABX00083）上跑通了基于 ESP-Claw 的 Agent：从电脑打开网页，用自然语言发起任务，板子可以调用工具查询网络、操作本地文件，并通过 SSH 管理已授权的 Ubuntu 服务器。')
p('我更想把这个项目做成家庭数字设备的运维助手。家里的 NAS、路由器、家庭服务器和 Home Assistant，往往各有一套管理入口。希望以后能用一句话完成状态查询和常见维护，而不是每次都要记住在哪个页面、哪台机器上操作。本阶段先把底层执行能力和验证流程做扎实。')

h('目前的运行方式')
p('当前采用“板端 Agent 加云端大模型”的方式：Agent 的执行流程、工具调用和设备管理运行在 Nano ESP32 上，模型推理由云端 API 提供。本阶段使用 MiniMax 接口。电脑负责打开网页和开发验收，不需要再常驻一个电脑端 Agent 来代替板子执行任务。')
code('电脑浏览器 → Nano ESP32 上的 ESP-Claw\n                         ├─ 云端模型 API 进行推理\n                         ├─ 板端文件系统与 Lua 执行\n                         └─ SSH → 已授权的局域网服务器')
p('界面继续复用 ESP-Claw 原有的 Web UI，在原界面中补充连接、主机、凭据和审批等能力。板载页面与 Cloudflare 托管页面使用同一套前端资源，没有另做一个功能割裂的小控制台。')

h('让 Agent 在板上写一个 Lua 脚本')
p('第一个测试很直接：让 Agent 自己创建 Lua 文件，计算 1 到 37 的平方和，断言结果等于 17575，再打印标记。网页中能看到它依次调用 write_file、lua_run_script 和 read_file，完成创建、执行、读回。')
code('DESKTOP_LUA_0930_OK 17575')
p('之后又独立读取文件并重新执行，确认不是只在聊天里“说自己做了”。原版文件管理页也测了打开、编辑、保存和刷新读回；故意写入一个会报错的测试脚本后，正常脚本仍能继续运行。')

doc.add_page_break()
h('通过 SSH 创建和运行远端脚本')
p('第二个测试更接近运维场景：让 Agent 通过板上的 ssh_cli 工具连接一台已配置凭据、已核对主机指纹的 Ubuntu，在新建的独立临时目录里写入 check.sh，再执行并读回内容。测试没有修改现有服务或业务文件。')
code('#!/bin/sh\nset -eu\necho "DESKTOP_SHELL_0930_OK"\nhostname\nprintf \'alpha\\nbeta\\n\' | grep beta')
p('最终脚本返回了测试标记、目标主机名和 beta，退出码为 0，标准错误为空。我另外通过校验同一主机指纹的 SFTP 连接读回文件，再独立执行一次，结果一致。')
p('这里有个小插曲：Agent 最初把 grep 放在脚本外围做验证，check.sh 内部只有 printf。虽然回复说通过了，读回文件后仍能发现差异。反馈之后，它才把管道写入脚本内部。因此这次验收不只看模型回复，还要检查实际文件、输出和退出码。')

h('这次真正踩到的坑是 Shell 转义')
p('简单的 hostname 命令能成功，不代表复杂脚本就能成功。最开始加入变量、引号和换行后，Agent 连续调整命令仍然失败。排查发现，原入口使用的 ESP 控制台分词器不是 POSIX Shell 解析器，会吞掉部分不认识的反斜杠转义。SSH 链路正常，命令却在传递过程中变了。')
p('这次给 ssh_cli 增加了下面的原始脚本格式。分隔符后的内容直接交给远端 Shell，不再让脚本经历一轮控制台引号解析；原有的权限、主机指纹、长度和超时限制仍然保留。')
code('sshctl exec HOST -- SCRIPT')
p('修复后测试了 $()、引号、真实换行、grep 管道、标准输出与标准错误、非零退出码、输出截断，以及命令超时后再次执行。这些场景均已通过。需要强调的是：Lua 在 ESP32 上运行，sh、bash、grep 等程序在 SSH 连接的 Linux 服务器上运行，ESP32 本身没有因此变成 Linux 主机。')

h('自动执行也需要明确的权限范围')
p('主机与凭据分开管理，主机引用凭据，秘密不在列表中回显。目前支持固定巡检、单次审批和直接执行策略，也提供一键 Full Auto。Full Auto 只放开已配置且启用的 SSH 主机，仍检查主机指纹，不会自动信任扫描到的新设备，也不是免账号密码登录。')
p('本轮测过拒绝审批、重复批准只执行一次、停用主机、错误指纹拦截，以及重启后不重复执行旧任务。验收结束已恢复原主机策略，并关闭 Full Auto。板端 NVS 目前尚未加密，不能把物理访问当作安全隔离。')

doc.add_page_break()
h('网络发现和长期记忆也做了实测')
p('LAN 发现由板端原生工具完成，根据当前 Wi-Fi 的 IP 和掩码推导扫描范围，不写死某一个网段。本轮分 8 页扫描，观察到路由器和两台开放 22 端口的设备。这里只对预先授权的 Ubuntu 做了登录；端口有响应不等于设备身份可信，缓存也不代表此刻仍在线。Agent 已能调用 lan_cli 读取累计发现结果。')
p('长期记忆则用随机测试标记验收：先存入记忆，重启后再用一个新的网页会话查找，Agent 通过 memory_recall 返回了正确标记。更新、删除和删除后的重启检查也已通过。')

h('网页和离线入口的进度')
p('这轮优先验收电脑端。板子换了 DHCP 地址后，旧网址无法访问，也顺带暴露了连接栏写死旧 IP 的问题。现在连接栏会在确认板载接口后使用当前地址，连接探测增加了超时余量，并防止旧探测结果覆盖新连接。断网时配置保存会被禁用，恢复网络后可手动重新加载。')
p('同一套网页已经部署到 Cloudflare，可信 HTTPS 下的 PWA 缓存也做了断网重开测试。但“公网页面能打开”和“能从公网控制家中的板子”是两回事：当前公网页面只是界面托管，不是远程中继，离线缓存也不意味着云端模型能离线推理。')
p('蓝牙方面，本轮用 Windows 上的真实 BLE 客户端验证了状态读取、Wi-Fi 扫描、SSH 巡检、Full Auto 切换，以及错误密钥、篡改和重放拦截。安卓手机和浏览器蓝牙选择器的完整交互还要单独验收，暂时不把它们写成已经完成。')

h('本阶段的验收结果')
for text in [
    '原版网页聊天到模型、板端工具和结果回复的链路已跑通。',
    '板端 Lua 文件创建、执行、编辑读回，以及远端 SSH 脚本创建与执行已验证。',
    '主机与凭据管理、审批、Full Auto、长期记忆和原生 LAN 发现已完成本轮测试。',
    '固件与前端构建通过，17 项前端及 BLE/PWA 自动测试通过，板载与公网的 7 个前端资源逐字节一致。',
    '更新前备份了应用与 NVS，只写应用分区；重启后原有主机、凭据、发现缓存仍然保留。',
]:
    p('• ' + text)

h('接下来继续做什么')
p('下一步先补安卓手机端的真实操作体验，再研究没有常驻电脑时的公网访问方案。比赛另一块 MAX32666FTHR# 的联动还没有完成，后续需要把它的本地采集或控制任务落到具体场景，而不是为了凑板子数量随便接上去。')
p('定时巡检、异常告警和自动恢复也还需要继续做成可验证的场景。目前已有的基础工具能支持继续开发，但还不能把整个“家庭设备自动运维”都算作完成。也欢迎大家交流：如果家里已经有 NAS、Home Assistant 或小服务器，你最希望先自动化哪一类维护工作？')

doc.core_properties.title = '2026 DigiKey得捷大赛 AI家庭设备管家进度分享'
doc.core_properties.subject = 'Nano ESP32 板端 Agent 与 SSH 开发进度'
doc.core_properties.author = ''
doc.core_properties.last_modified_by = ''
doc.core_properties.comments = ''
OUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(OUT)
print(str(OUT))
print('paragraphs:', len(doc.paragraphs))
