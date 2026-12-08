# 眼镜上的 DeepSeek 个人助手：设计（2026-12-08）

## 要做什么、为什么

在 Rokid Glasses（乐奇二代）上做一个**真正的个人助手**：戴着眼镜说话，它能理解、能去办事（通过各种 MCP 接到常用服务）、能记住你（长期记忆），结果显示在镜片上并用 Rokid 自己的声音念出来。

「大脑」用 DeepSeek 开源的 **DeepSeek Harness**（以下简称 Harness），跑在家里那台一直开着的 **Mac mini** 上，不在这台 MacBook 上。用户明确选了 Harness（而不是 Claude Agent SDK），想要的是「眼镜上的 DeepSeek」。

## 目标

1. 眼镜上打开助手后，说话 → 识别成文字 → 交给 Mac mini 上的 Harness → 回答显示在镜片上并播报。
2. 识别、播报、唤醒都用 Rokid 系统自带的能力，不自己接语音服务。
3. Harness 通过 MCP 接外部服务；接多少、接哪些可以随时在 Mac mini 上加，不用改眼镜端。
4. 有跨会话的长期记忆：今天说过的偏好，明天还记得。
5. 在外面（手机热点 / 4G）也能用，不只在家里局域网。
6. **出行**：问「附近有什么吃的」「怎么去 XX」时，Harness 用高德 MCP 查地点，然后让**眼镜自带的系统导航**直接开始导航。

## 不做（这一版）

- 不让系统助手（没打开我们应用时说「乐奇，xxx」）把问题转给 Harness——官方没有这种接法。每次先说「乐奇，打开 DeepSeek 助手」。
- 不做主动推送提醒（Rokid「通知下发」接口能做，放到第二版，见文末）。
- 不上架应用商店。这是个人自用，装法沿用躲方块的「Studio 本地导入 → AIX 打包 → 手机更新资源包」。
- 不在眼镜上跑任何模型或 Harness 本身。

## 反目标（做到了也算失败）

- **一句话就能在 Mac mini 上干出不可挽回的事**（删文件、发邮件、付款），而用户没有确认过。
- 助手的入口对公网裸奔：任何人知道网址就能让 Mac mini 执行命令。
- 改动 Mac mini 上现有的 SSH 隧道（`mm.llamaindex.chat`），导致远程登录失联。
- Harness 一升级配置就坏，助手突然不能用。

## 已知约束（都已核实）

**Harness**（github.com/deepseek-ai/deepseek-harness，MIT，仍是预览版，最新 `dsh-v0.2.3-alpha.4`，2026-12-05）
- Python SDK 包名 `deepseek-harness-sdk`，Python ≥ 3.10，支持 macOS 14+ arm64；自带原生运行时，SDK 本身不需要 Node。
- 入口 `from deepseek_harness import DeepSeekHarness`，上下文管理器；`harness.run(text, session_id=...)` 返回 `result.final_response`；`harness.resume_session(id)` 可从 `<dsh_home>/sessions/*.jsonl` 恢复会话（要用同一个 `dsh_home` 和工作目录）。
- SDK 和 Harness 之间是本机进程间通信（JSON-RPC over stdio），**没有对外的网络接口**。网页界面虽然能开端口，但它的 API 没有文档，不用。
- MCP：官方插件 `@deepseek-ai/dsh-mcp-client`，支持 `stdio` 和 `streamable-http`；在 YAML 补丁文件里每个服务一行（`$DSH_HOME/cordis.patch.yml` 或 `$DSH_HOME/profiles/<名>/cordis.patch.yml`，SDK 用 `patches=` 传入）。工具名 `mcp__<serverName>__<工具名>`。stdio 子进程会过滤掉名字含 KEY/TOKEN/SECRET/PASSWORD 的环境变量，密钥要在该行 `env` 里显式给。
- **没有内置长期记忆**。官方给了三个默认关闭的记忆 MCP 参考配置：MCP Reference Memory（本地知识图谱，存 `$HOME/.dsh-mcp-reference-memory.jsonl`）、Memorix、Engram。
- `sdk-minimal` 预设固定 `danger-full-access`（不做任何权限拦截）。标准的 `sdk` 预设提供三档权限：`read-only`、`workspace-write`、`danger-full-access`（`python/sdk/README.md`）。
- **审批可以交给调用方**：`approval_requests=True` 时，需要审批的操作会通过 `approval/request` 发给 SDK 调用方，带 `toolName` 和 `reason`，调用方回 `approved` / `rejected`；回复无效或连接断开一律按拒绝处理。
- SDK 文档没写是否支持流式输出。

**眼镜（AIUI）**
- `SpeechRecognition`：系统语音识别，需 `RECORD_AUDIO` 权限，须在页面可交互时 `start()`。
- `speechSynthesis.speak(utterance)`：系统声音播报，默认排队，**没有 `cancel()`，停不下来**；要能打断得用 `speechSynthesis.synthesize()` + `SpeechAudioPlayer`（有 `stop()`）。
- `onVoiceWakeup(event)`：应用打开时说「乐奇 / Hi Rokid」或点触控 AI 键触发（`event.keyword` 区分），可 `event.preventDefault()` 拦下系统助手的默认行为——**真机上是否真能拦住还没验证**。
- 联网：`fetch`（可读流式响应体）、`WebSocket`、`EventSource`；正式请求要求 HTTPS。调试阶段访问未报备域名（ntfy.sh）能通。
- 定位：`navigator.geolocation`（需 `GEOLOCATION` 权限），坐标是 WGS-84；`Geocoder` 可把坐标转成地址。
- **系统导航**：`navigator.maps.getCapabilities()` 查支持的出行方式（`walking` / `cycling` / `driving`，因设备而异）；`navigator.maps.navigate({ destination, travelMode })`，目的地可以是完整地址，也可以是**高德 POI**（`{ type: 'poi', provider: 'amap', id }`）。同一时间只能有一个导航；导航会自己用当前位置。
- 显示：`<streamdown>` 组件可流式渲染 Markdown；屏幕 480×352，单色绿。
- 按键：躲方块里用到 `Enter`（单击）、`ArrowUp/ArrowDown/ArrowLeft/ArrowRight`（滑动）；二代的编码官方标注「未验证」，躲方块的真机确认清单里这一项也还没勾。`Backspace` 默认是返回/退出。

**Mac mini**（`ssh mini-remote`，用户 `apple`）
- macOS 26.5，arm64，16 GB；有 `uv`（`~/.local/bin`）和 uv 管的 Python 3.12；**没有 Node**、没有 Homebrew 下的 `cloudflared`；**没有设置 `DEEPSEEK_API_KEY`**（这台 MacBook 上有）。
- 现有一条 Cloudflare 隧道（`~/.remote-access/`，`cloudflared` 二进制也在这里），只转发 `mm.llamaindex.chat` → 本机 SSH，用 `caffeinate` 保持不睡眠。域名 `llamaindex.chat` 在用户的 Cloudflare 账号下，这台 MacBook 的 `~/.cloudflared/cert.pem` 有管理权限。

**这台 MacBook 上已有的工具，能搬到 Harness 的程度不同**
- 高德地图 `amap`：远程 HTTP MCP，带 key 就能搬。
- Obsidian：本地 stdio 脚本，笔记库在这台 MacBook 上——Mac mini 上没有，搬不过去，除非笔记库同步到 mini。
- 淘宝 `taobao`：本机 127.0.0.1 上的服务，搬不过去。
- Gmail 是 claude.ai 的连接器，飞书是 `lark-cli` 命令行——都不是 Harness 能直接接的 MCP，要另找 MCP 或让 Harness 通过命令行调用。

## 方案对比

| | 做法 | 取舍 |
|---|---|---|
| **A. Harness 当大脑（选定）** | 眼镜应用 ⇄ HTTPS ⇄ Mac mini 上的中转站（Python SDK 驱动 Harness）⇄ MCP + 记忆 MCP | 用 DeepSeek 模型、便宜、全是自己的；代价是 MCP 要在 Harness 里重配，Harness 预览版会变，要锁版本 |
| B. Claude Agent SDK 当大脑 | 同上，只换大脑 | 现有 MCP/记忆几乎直接复用、接口稳；但按 Claude 计费，也不是「眼镜上的 DeepSeek」 |
| C. 眼镜直接开 Harness 网页界面 | — | 放弃：眼镜不能显示网页，网页界面的 API 没文档 |

用户选了 A。中转站对「大脑」做一层薄封装，以后想换 B 只改这一层。

## 整体结构

```
眼镜（AIUI 应用「DeepSeek 助手」）
  唤醒/单击 → 系统识别 → 显示你说的话
  → POST https://<子域名>.llamaindex.chat/v1/ask （带口令）
  ← 流式回来：状态（正在查日历…）/ 正文 / 结束
  → 镜片显示 + 系统声音播报
        ⇅ Cloudflare 隧道（新开一条，不碰 SSH 那条）
Mac mini
  中转站（Python，uv 管理，launchd 常驻，只监听 127.0.0.1）
    └─ deepseek-harness-sdk（版本锁死）
         ├─ DeepSeek 模型（DEEPSEEK_API_KEY）
         ├─ MCP 若干（配置在 $DSH_HOME 的补丁文件里）
         └─ 记忆 MCP（MCP Reference Memory，本地文件）
```

### 1. 眼镜端：`deepseek-assistant/`（AIUI 应用，单个全屏 Page）

画面三种状态，单色绿、居中：
```
┌──────────────────────────────┐
│ DeepSeek 助手        ● 已连接 │
│                              │
│  说「乐奇」或单击开始提问       │   ← 待命
└──────────────────────────────┘
┌──────────────────────────────┐
│ 你：明天上午有什么安排          │
│ ▸ 正在查日历…                 │   ← 处理中（显示 Harness 正在用的工具）
└──────────────────────────────┘
┌──────────────────────────────┐
│ 你：明天上午有什么安排          │
│ 10 点和老王开会，11 点半…▌      │   ← 回答（streamdown 流式），同时播报
└──────────────────────────────┘
```
- **开始提问**：`onVoiceWakeup`（拦下默认行为）或单击（`Enter`）→ `SpeechRecognition` 开始听，`lang='zh-CN'`；拿到最终结果后发出。
- **回答期间**：再次单击 = 打断（停止显示和播报，中转站取消这次请求）。
- **滑动**：上下滚动长回答。
- **新话题**：说「新话题」/「换个话题」（眼镜端识别到这几个词就不发给 Harness，直接让中转站开新会话）。
- **退出**：`Backspace` 默认行为。
- 播报：回答按句切分，逐句 `speechSynthesis.synthesize()` + `SpeechAudioPlayer` 播放（这样单击打断时能 `stop()`）；只念正文，不念状态行。Markdown 符号播报前去掉。
- **确认危险操作**：收到中转站的 `confirm` 事件时，画面显示「要做：<操作说明>　单击确认 / 下滑取消」并播报一遍；单击 → 确认，下滑或 30 秒没反应 → 取消。
- **带上位置**：每次提问时，眼镜取一次当前位置（`getCurrentPosition`，允许用几分钟内的缓存），随问题一起发给中转站；拿不到位置就不带，不影响提问。
- **开始导航**：收到中转站的 `navigate` 事件（高德 POI id 或地址、出行方式、地点名）时，画面显示「导航去 <地点名>　单击开始 / 下滑取消」，单击后调用 `navigator.maps.navigate`；设备不支持该出行方式时换成支持的那种，或者告诉 Harness 失败了。导航开始后由系统导航接管画面。
- 连接状态：打开时请求 `/v1/health`，显示「已连接 / 连不上 Mac mini」。
- 中转站地址和口令写在应用代码的配置常量里（个人自用、不上架，见「安全」）。

### 2. 中转站：`assistant-relay/`（Python，uv 项目，部署到 Mac mini）

- 只监听 `127.0.0.1`，由隧道对外。
- 接口：
  - `GET /v1/health` → `{ok, harnessVersion}`
  - `POST /v1/ask` `{text, location?}`（`location` 是眼镜的 WGS-84 坐标和精度） → 流式返回（SSE 格式的事件：`status`、`delta`、`done`、`error`）。如果 SDK 拿不到流式输出，就只发 `status` 心跳，最后一次性发全文。
  - `POST /v1/new-topic` → 开新会话。
  - `POST /v1/confirm` `{id, approve}` → 回答一次审批。`/v1/ask` 的事件流里多一种 `confirm` 事件（`id`、操作说明），等眼镜回答后 Harness 才继续。
  - **每日上限**：每天最多处理多少次提问（初值 300，可在 `.env` 改），超了返回「今天额度用完了」，防止口令泄露后被刷 DeepSeek 费用。
  - 每个请求必须带 `Authorization: Bearer <口令>`，否则 401。
- **眼镜能力工具**：中转站自己再提供一个本机 MCP 服务（只监听 127.0.0.1，streamable HTTP），配进 Harness，里面两个工具：
  - `get_user_location`：返回这次提问带来的位置，**换算成高德用的 GCJ-02 坐标**（高德 MCP 用 GCJ-02，直接用 WGS-84 会偏几百米），附带精度。
  - `start_navigation(poi_id | address, travel_mode, name)`：不在 Mac mini 上做任何事，只往当前 `/v1/ask` 的事件流里发一个 `navigate` 事件，返回「已发到眼镜，等用户确认」。
- **会话**：中转站自己记「当前会话 id」（存一个小文件），每次提问都续用同一个会话，直到「新话题」。重启后用 `resume_session` 接上。同一时间只处理一个提问，后来的排队或直接拒绝（「上一个问题还在处理」）。
- **大脑封装**：`Brain` 接口只有 `ask(text) -> 事件流` 和 `new_topic()`，Harness 实现放在一个文件里，以后换 Claude 只换这个文件。
- **超时**：单次提问上限（初值 120 秒），超时返回错误让眼镜说「这次太久了」。
- 常驻：`launchd` 的 LaunchAgent，开机自启、崩溃自动拉起；日志写到 `~/Library/Logs/assistant-relay/`。

### 3. Harness 配置（在 Mac mini 上）

- `deepseek-harness-sdk` **锁死一个确切版本**（写在 `pyproject.toml` / `uv.lock` 里），升级要手动改、先测。
- 用标准的 **`sdk` 预设，权限 `workspace-write`**（只能在工作目录里写，不能改 `~/.remote-access/` 等别处），并打开 `approval_requests=True`：Harness 要做需要审批的事时，中转站把它转成 `confirm` 事件发给眼镜，等你确认。**不用 `sdk-minimal`**（它固定全权限、不能审批）。
- 实现时要先验证：MCP 工具调用会不会走审批。如果不走，那么能「发送 / 删除 / 付款」的 MCP 就不接，或者在补丁里只开放它的查询类工具。
- 独立的 `DSH_HOME`（例如 `~/assistant/dsh-home`）和工作目录（`~/assistant/workspace`），不和别的东西混。
- 系统提示（助手人设）：简体中文、回答简短适合眼镜屏幕（先给结论，3～5 行内）、**发送 / 删除 / 付款 / 对外发布前必须先把要做的事复述给用户、等用户说「确认」再做**、记得把用户的偏好和重要事实存进记忆、回答前先查记忆。
- MCP 第一批：
  - **高德地图**：这台 MacBook 上 Claude Code 已配的远程 HTTP MCP（`https://mcp.amap.com/mcp`，key 在网址参数里），照搬到 Harness 补丁里，key 放 `.env`。系统提示里写明：用户问路、问附近时先 `get_user_location`，再用高德查，要去某地时调 `start_navigation`。
  - **眼镜能力**：上面中转站自带的那个 MCP。
  - 记忆：**MCP Reference Memory**（官方参考配置之一，纯本地文件、不需要额外的模型或 key，最简单）。需要在 Mac mini 上装 Node（它用 `npx` 启动）。
  - 其他服务（邮件、日历、笔记、飞书……）这一版不接，以后在 Mac mini 上加补丁就行。
- `DEEPSEEK_API_KEY` 放在 Mac mini 上中转站的 `.env`（不进 git），由中转站传给 Harness。

### 4. 隧道

- 在 Mac mini 上**新开一条** Cloudflare 隧道（独立配置文件、独立 launchd 任务），子域名例如 `glass.llamaindex.chat` → `http://127.0.0.1:<中转站端口>`，兜底规则 404。
- 不修改 `~/.remote-access/` 下现有的 SSH 隧道。
- 隧道建好前，中转站的口令校验必须已经生效。

## 安全

- 对外只有一个 HTTPS 子域名，必须带口令；口令足够长（随机 32 字节以上），存在 Mac mini 的 `.env` 和眼镜应用代码里。
- 口令会被打进 AIX 包。因为不上架、只装在自己眼镜上，接受这个风险；万一泄露，在 Mac mini 上换口令、重新打包即可。
- 不用全权限，用 `read-only`（`PERMISSION_MODE`，默认值）：Harness 自带的 bash 任何写操作都要提权，提权请求转到眼镜上由你单击确认，断线或 35 秒不理一律拒绝。系统提示里的「先复述再确认」只是第二道保险。
  - 实测（2026-12-08）：原先的 `workspace-write` 能直接写 `/tmp`，不经审批，所以改成 `read-only`；改后写 `/tmp` 会在眼镜上弹确认，超时被拒、文件没建出来。
  - 实测：bash 的环境变量里没有任何 key/token 字样的变量；记忆 MCP、高德 MCP、眼镜 MCP 不受沙箱影响，照常可用。
  - 续上的旧会话会沿用当初的权限，所以每次恢复会话都显式传当前权限。
- 这一版不单独建一个低权限的 macOS 用户：Harness 仍以 `apple` 身份运行，bash 读得到 `apple` 能读的任何文件（实测读到了家目录里的文件，包括理论上的 `~/assistant/.env`），但写不了。系统提示要求它不读文件、不说出任何密钥。真要更严，第二版再考虑。
- 每日提问上限防止被刷费用。

## 测试

- **先做联网试探**：搭完中转站和隧道后，第一件事是做一个只会请求 `/v1/health` 的最小眼镜包，走真实的「Studio 导入 → AIX 打包 → 手机更新资源包」装到眼镜上，确认装好的版本能连上 `glass.llamaindex.chat`（躲方块没联过网，未报备域名在正式安装后能不能通还不知道）。连不上就先去 Rokid 开发者后台报备域名，再继续。
- 中转站：用假的 `Brain` 跑单元测试（口令校验、流式事件格式、排队、超时、新话题、重启后续会话）。
- 真 Harness 冒烟：在 Mac mini 上用命令行发一句话，确认能回答、能调用记忆 MCP（第二次会话问「我刚才说我喜欢什么」能答上）。
  - 结果（2026-12-08，经公网地址）：记忆跨新话题能答上（存在 `state/memory.jsonl`，约 5 秒）；「带我去西湖断桥」依次用记忆→眼镜位置→高德→发出 `navigate`（带高德 POI id），约 8 秒；记忆+位置+高德一起用约 13 秒（新会话第一句启动要多几秒）。
  - Harness 不推逐字片段，每一步说完才给一整段，所以眼镜上是一段一段出字，不是逐字。
- 眼镜端：`aix check`、`aix preview --dev`（预览里没有真语音，用一个调试输入框/假识别代替）。
- 真机清单：唤醒拦截是否生效、识别是否准确、播报是否顺、在 4G 下延迟多少、单击打断是否灵。

## 第二版（不在这次）

- 主动提醒：Mac mini 用 Rokid「通知下发」接口（`POST https://rcs.rokid.com/metis/callback/message`，需要账号 SK、自己的账号 ID、智能体 ID）往眼镜推消息，点开进入助手。
- 拍照问：眼镜拍照发给 Harness（要确认 DeepSeek 模型能不能看图）。

## 已和用户定下

- 走方案 A（Harness 当大脑），跑在 Mac mini 上。
- 用 Rokid 自带的唤醒、识别、播报。
- 第一批接：高德地图 + 眼镜系统导航 + 记忆。
- `DEEPSEEK_API_KEY`：这台 MacBook 上那把已作废，用户**新生成一把**，由用户自己写进 Mac mini 的 `~/assistant/.env`（不经过聊天、不进 git）。部署步骤里要给用户一条不留命令历史的写入命令。

## 我替你定的（可以改）

- 应用名「DeepSeek 助手」，打开说「乐奇，打开 DeepSeek 助手」。
- 记忆用 MCP Reference Memory。
- 一直续同一个会话，说「新话题」才换。
- 子域名 `glass.llamaindex.chat`，单独一条隧道。
- 回答控制在 3～5 行，按句播报。
- 开始导航前也要单击确认（识别错地名时不会直接开走）。
- 危险操作在眼镜上确认：单击确认、下滑或 30 秒不动就取消。
- 每天最多 300 次提问。
- 不单独建低权限 macOS 用户，靠 `workspace-write` + 审批。

## 留给实现的

- 中转站用哪个 Web 框架、端口号、日志格式。
- SSE 还是分块纯文本（看眼镜端 `fetch` 流读取哪个更顺）。
- Node 在 Mac mini 上的安装方式。
- 句子切分和 Markdown 去符号的细节。
