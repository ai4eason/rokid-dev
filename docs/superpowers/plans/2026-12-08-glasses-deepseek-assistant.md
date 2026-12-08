# 眼镜 DeepSeek 个人助手 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 戴着 Rokid 眼镜说话，Mac mini 上的 DeepSeek Harness 回答、查高德、发起眼镜系统导航、记住用户。

**Architecture:** 眼镜端 AIUI 应用 `deepseek-assistant/` 用系统语音识别/播报，经 HTTPS（独立 Cloudflare 隧道 `glass.llamaindex.chat`）调用 Mac mini 上的中转站 `assistant-relay/`。中转站用 `deepseek-harness-sdk`（`sdk` 预设、`workspace-write`、审批转给眼镜）驱动 Harness，并自带一个只在本机的「眼镜能力」MCP（取位置、发起导航）。

**Tech Stack:** Python 3.12 + uv、FastAPI + uvicorn、`mcp`（FastMCP，streamable HTTP）、`deepseek-harness-sdk==0.2.3a3`、pytest + httpx；AIUI（`.ink`、`aix` CLI）、node 测试脚本；cloudflared、launchd。

**Spec:** `docs/superpowers/specs/2026-12-08-glasses-deepseek-assistant-design.md`

## Global Constraints

- `deepseek-harness-sdk` 锁死 `==0.2.3a3`（写进 `pyproject.toml`，`uv.lock` 提交）。
- Harness：`profile="sdk"`，权限 `workspace-write`，`approval_requests=True`；**不用 `sdk-minimal`**。provider `deepseek-official`，model `deepseek-v4-flash`。
- Mac mini 目录：`~/assistant/`（`dsh-home/`、`workspace/`、`.env`、`state/`），代码在 `~/assistant/relay/`。
- 中转站对外端口 `127.0.0.1:8787`（隧道指向它）；眼镜能力 MCP `127.0.0.1:8788`（**隧道不指向它**）。
- 每个 `/v1/*` 请求必须 `Authorization: Bearer <RELAY_TOKEN>`；`RELAY_TOKEN` 随机 32 字节以上。
- 每日提问上限默认 `300`（`.env` 的 `DAILY_LIMIT`）；单次提问上限 `120` 秒；审批等待 `30` 秒（中转站兜底 `35` 秒），超时一律拒绝。
- 不碰 Mac mini 的 `~/.remote-access/`（现有 SSH 隧道）。
- 密钥（`DEEPSEEK_API_KEY`、高德 key、`RELAY_TOKEN`）只在 Mac mini 的 `~/assistant/.env`，不进 git，不出现在聊天里；`DEEPSEEK_API_KEY` 由用户自己写入。
- 眼镜端文案用简体中文；应用名「DeepSeek 助手」。
- 提交只提交自己的改动；作者照仓库现有设置；结尾带 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。

## 事件协议（各任务共用）

`POST /v1/ask` 返回 `text/event-stream`，每条 `data: <JSON>\n\n`，JSON 是下列之一：

| type | 字段 | 含义 |
|---|---|---|
| `status` | `text` | 处理进度，如「正在查高德地图…」 |
| `delta` | `text` | 回答的新增文字 |
| `confirm` | `id`, `summary` | 需要用户确认的操作（等 `POST /v1/confirm`） |
| `navigate` | `destination`（`{type:'poi',provider:'amap',id}` 或 `{type:'address',address}`）, `travel_mode`（`walking`/`cycling`/`driving`）, `name` | 请眼镜确认后发起系统导航 |
| `done` | `text` | 结束，`text` 是完整回答 |
| `error` | `message` | 出错（中文，可直接播报） |

## Review Focus

1. **断网 / 隧道不通 / 口令错**：眼镜应显示「连不上 Mac mini」或「口令不对」，而不是一直转圈 → Task 6 测 `/v1/health` 失败和 401 分支。
2. **识别出空文字或只有标点**：不应发给 Harness → Task 6 测 `shouldSend('')`、`shouldSend('。')` 为 false。
3. **上一个问题还没答完又提问**：中转站返回 409 + 中文提示，眼镜显示它，不并发跑两个 → Task 1 测试。
4. **审批 / 导航确认时用户不理**：30 秒后自动取消，Harness 收到拒绝并继续说一句话结束 → Task 1（中转站超时拒绝）与 Task 6（眼镜端倒计时）测试。
5. **拿不到定位**（权限被拒、室内超时）：提问照常发，只是不带 `location`；Harness 调 `get_user_location` 时得到「没有位置」 → Task 2、Task 6 测试。

---

### Task 1: 中转站骨架（口令、限额、排队、超时、事件流）

**Files:**
- Create: `assistant-relay/pyproject.toml`, `assistant-relay/.gitignore`（含 `.env`、`state/`）, `assistant-relay/.env.example`
- Create: `assistant-relay/relay/config.py`, `relay/events.py`, `relay/brain.py`, `relay/app.py`, `relay/limits.py`
- Test: `assistant-relay/tests/test_app.py`, `tests/fake_brain.py`

**Interfaces:**
- Produces:
  - `config.Settings`（pydantic-settings，读 `.env`）：`relay_token: str`, `daily_limit: int = 300`, `ask_timeout_s: float = 120`, `confirm_timeout_s: float = 35`, `state_dir: Path`, `deepseek_api_key: str = ''`, `amap_key: str = ''`, `dsh_home: Path`, `workspace: Path`, `mcp_port: int = 8788`
  - `events.Event = dict`；构造函数 `status(text)`, `delta(text)`, `confirm(id, summary)`, `navigate(destination, travel_mode, name)`, `done(text)`, `error(message)`；`to_sse(event) -> bytes`
  - `brain.AskContext`：dataclass `location: Location | None`, `emit: Callable[[Event], None]`；`Location`：`lat: float, lon: float, accuracy: float | None`（WGS-84）
  - `brain.Brain`（Protocol）：`version: str`（health 里的 `harnessVersion`）；`async def ask(self, text: str, ctx: AskContext) -> str`（过程中用 `ctx.emit` 发 `status`/`delta`/`confirm`，返回完整回答）；`async def new_topic(self) -> None`；`def resolve_confirm(self, confirm_id: str, approve: bool) -> bool`（找不到返回 False）
  - `brain.ActiveRequest`：模块级单例 `current: AskContext | None`，Task 2 的 MCP 工具读它
  - `app.create_app(settings: Settings, brain: Brain) -> FastAPI`
  - `limits.DailyCounter(path: Path, limit: int)`：`try_take() -> bool`（按本地日期计数，存 JSON 文件，重启不丢）

- [ ] **Step 1: 建 uv 项目**：`cd assistant-relay && uv init --package --name assistant-relay --python 3.12`，`uv add fastapi uvicorn pydantic-settings "mcp==2.3.0" "deepseek-harness-sdk==0.2.3a3"`，`uv add --dev pytest pytest-asyncio httpx`。
- [ ] **Step 2: 写失败测试 `tests/test_app.py`**（用 `httpx.AsyncClient(transport=ASGITransport(app))` + `tests/fake_brain.FakeBrain`，FakeBrain 可配置：发若干事件后返回文字 / 抛异常 / 卡住 / 发 confirm 后等结果）：
  - `test_health_requires_token`：无头 → 401；对的口令 → 200 且 JSON 有 `ok: True`、`harnessVersion`。
  - `test_ask_streams_events`：FakeBrain 发 `status('想一下')`、`delta('你好')` 返回 `'你好'` → 流里依次是 `status`、`delta`、`done{text:'你好'}`。
  - `test_ask_rejects_when_busy`：第一个请求卡住时第二个 → 409，`detail == '上一个问题还在处理'`。
  - `test_ask_timeout`：`ask_timeout_s=0.1`，FakeBrain 卡住 → 流以 `error{message:'这次太久了，请再问一次'}` 结束，之后新请求可以进来。
  - `test_brain_exception_becomes_error_event`：FakeBrain 抛 `RuntimeError` → `error{message:'出错了：…'}`，不返回 500。
  - `test_daily_limit`：`daily_limit=1`，第二次 → 429，`detail == '今天额度用完了'`。
  - `test_confirm_roundtrip`：FakeBrain 发 `confirm('c1','发邮件给老王')` 并等 `resolve_confirm`；测试并发 `POST /v1/confirm {id:'c1', approve:true}` → 200，FakeBrain 收到 True；未知 id → 404。
  - `test_new_topic`：`POST /v1/new-topic` → 200，FakeBrain 的 `new_topic` 被调用一次。
  - `test_ask_passes_location`：body `{text:'附近', location:{lat:30.1, lon:120.2, accuracy:15}}` → FakeBrain 收到的 `ctx.location` 等值；无 `location` → `None`；`ActiveRequest.current` 在请求期间为该 ctx、结束后为 `None`。
  - `test_empty_text_rejected`：`text` 去空白后为空 → 422。
  - `test_client_disconnect_cancels_brain`：客户端中途断开 → `brain.ask` 被取消（FakeBrain 收到 `CancelledError`），锁释放，下一个请求可进来。
- [ ] **Step 3: 跑 `uv run pytest -q`**，预期全部 FAIL（模块不存在）。
- [ ] **Step 4: 实现 config / events / limits / brain / app**。`/v1/ask` 用 `StreamingResponse`：`asyncio.Queue` 收 `ctx.emit` 的事件（emit 必须线程安全：`loop.call_soon_threadsafe`），`asyncio.wait_for(brain.ask(...), ask_timeout_s)`；单个 `asyncio.Lock` 防并发（拿不到立即 409）；限额在拿锁之后、调 brain 之前扣。
- [ ] **Step 5: `uv run pytest -q` 全部 PASS。**
- [ ] **Step 6: 提交** `git add assistant-relay && git commit -m "中转站骨架：口令、限额、排队、超时、事件流"`

### Task 2: 眼镜能力 MCP（位置 + 发起导航）

**Files:**
- Create: `assistant-relay/relay/coords.py`, `relay/glasses_mcp.py`
- Test: `assistant-relay/tests/test_coords.py`, `tests/test_glasses_mcp.py`

**Interfaces:**
- Consumes: `brain.ActiveRequest`, `brain.Location`, `events.navigate`
- Produces:
  - `coords.wgs84_to_gcj02(lat: float, lon: float) -> tuple[float, float]`（中国境外原样返回）
  - `glasses_mcp.build_server() -> FastMCP`，工具：
    - `get_user_location() -> dict`：有位置返回 `{lat, lon, accuracy, coord: 'GCJ-02'}`（已换算）；无位置返回 `{error: '眼镜这次没有提供位置'}`
    - `start_navigation(name: str, poi_id: str = '', address: str = '', travel_mode: str = 'walking') -> str`：`poi_id` 优先，否则用 `address`，两者都空返回错误文字；`travel_mode` 不在三种里时改为 `walking`；通过 `ActiveRequest.current.emit(navigate(...))` 发事件，返回 `'已发到眼镜，等用户单击确认'`；没有进行中的请求时返回 `'现在没有进行中的对话，无法导航'`
  - `glasses_mcp.serve(port: int)`：streamable HTTP，**只绑定 127.0.0.1**

- [ ] **Step 1: 写失败测试**：
  - `test_gcj02_known_point`：`wgs84_to_gcj02(39.908, 116.397)` 与 `(39.90940, 116.40324)` 相差都小于 `0.0005`（天安门附近，偏移约 500 米量级）。
  - `test_gcj02_outside_china_unchanged`：`wgs84_to_gcj02(48.85, 2.35) == (48.85, 2.35)`。
  - `test_location_tool_converts`、`test_location_tool_without_location`。
  - `test_start_navigation_emits_poi`：`poi_id='B0FFG'` → 事件 `destination == {'type':'poi','provider':'amap','id':'B0FFG'}`。
  - `test_start_navigation_address_fallback`、`test_start_navigation_requires_target`、`test_start_navigation_bad_mode_defaults_walking`、`test_start_navigation_no_active_request`。
  （直接调用工具函数，不走网络。）
- [ ] **Step 2: 跑测试，预期 FAIL。**
- [ ] **Step 3: 实现。** 坐标换算用公开的标准 GCJ-02 偏移算法（`a = 6378245.0`，`ee = 0.00669342162296594323`，境外判断用经度 72.004–137.8347、纬度 0.8293–55.8271 的矩形）。
- [ ] **Step 4: 测试 PASS。**
- [ ] **Step 5: 提交** `"眼镜能力 MCP：位置换算与发起导航"`

### Task 3: Harness 大脑（会话、流式、审批、MCP 配置、人设）

**Files:**
- Create: `assistant-relay/relay/harness_brain.py`, `relay/harness_config.py`, `relay/prompt.md`, `relay/main.py`
- Create: `assistant-relay/tests/fixtures/`（录下的真实通知）
- Test: `assistant-relay/tests/test_harness_brain.py`, `tests/test_harness_config.py`

**Interfaces:**
- Consumes: `Brain` 协议、`AskContext`、`events.*`、`Settings`、`glasses_mcp.serve`
- Produces:
  - `harness_config.write_patch(settings: Settings, path: Path) -> Path`：生成 Cordis YAML 补丁，三行 `@deepseek-ai/dsh-mcp-client`：
    - `id: mcp-amap`，`serverName: amap`，`transport: streamable-http`，`url: https://mcp.amap.com/mcp?key=${amap_key}`
    - `id: mcp-glasses`，`serverName: glasses`，`transport: streamable-http`，`url: http://127.0.0.1:8788/mcp`
    - `id: mcp-memory`，`serverName: memory`，`transport: stdio`，`command: npx`，`args: ['-y', '@modelcontextprotocol/server-memory@2.2.3']`，`env: {MEMORY_FILE_PATH: <state_dir>/memory.jsonl, PATH: <含 node 的 PATH>}`
    补丁写到 `state_dir/assistant.patch.yml`（权限 600，含 key）。行的确切 YAML 结构以 `packages/mcp/mcp-client/README.md`（Harness 仓库）和 `apps/cli/config/examples/mcp-memory/` 的示例为准。
  - `harness_brain.HarnessBrain(settings: Settings)`，实现 `Brain`：
    - 启动 `DeepSeekHarness(dsh_home, cwd=workspace, profile='sdk', provider='deepseek-official', model='deepseek-v4-flash', patches=(patch,), api_key=settings.deepseek_api_key, approval_requests=True)`
    - 当前会话 id 存 `state_dir/session.json`；启动时有就 `resume_session(id)`（失败则新开并记日志）；新会话第一次运行前发 `/permission workspace-write`
    - 每次提问：在线程里 `session.run(prefix + text, on_notification=..., time_zone='Asia/Shanghai')`，`prefix` 为 `prompt.md` 的人设（仅新会话首问加）；通知映射成 `delta` / `status`（工具调用 → `status('正在用<工具中文名>…')`，`mcp__amap__*` 叫「高德地图」，`mcp__memory__*` 叫「记忆」，`mcp__glasses__*` 叫「眼镜」，其他叫工具原名）
    - 审批：独立线程循环 `harness.client.next_request()`；`approval/request` → 生成 id，`emit(confirm(id, f'{toolName}：{reason}'))`，等 `resolve_confirm` 或 `confirm_timeout_s`，回 `{"outcome": "approved"|"rejected"}`；其他请求 `respond_error(-32601)`。审批回复的确切字段按 `examples/manage_plugins.py`。
    - 取消：`ask` 被取消时，若 SDK 有中断当前会话活动的方法（查 `client.py` 里的 cancel/interrupt）就调用；没有则让这次运行在后台跑完，期间锁不释放（新提问收到 409）。
    - `new_topic()`：生成新 id、写文件，下次提问用新会话。
  - `main.py`：`uv run python -m relay.main` 同时跑 `127.0.0.1:8787`（`create_app`）与 `127.0.0.1:8788`（`glasses_mcp`），同一事件循环。
- `prompt.md`（人设，原文写入）：简体中文；回答先给结论，3～5 行内，适合眼镜小屏；不用表格和代码块；问路/附近先调 `get_user_location`，再用高德查；用户要去某地时调 `start_navigation`（有 POI id 优先传 id）；发送/删除/付款/对外发布前先复述并等用户说「确认」；用户提到的偏好、人名、重要事实存进记忆；回答前先查记忆里相关内容。

- [ ] **Step 1: 录通知样本（需要用户先完成 Task 4 Step 2 写入 key；在 Mac mini 上跑）**：写 `scripts/record_notifications.py`，用真 Harness 问三句（「你好」、「记住我喜欢吃辣」、「杭州西湖附近有什么咖啡店」），把 `on_notification` 收到的每条原样 JSON 写入 `tests/fixtures/*.jsonl`；同时触发一次审批（问「在工作目录外创建文件 /tmp/x」）录下 `approval/request` 的 payload。
- [ ] **Step 2: 写失败测试**（用录下的样本和一个假 `HarnessClient`，不启真 Harness）：
  - `test_patch_has_three_servers`：`write_patch` 产出的 YAML 能解析，`serverName` 集合为 `{'amap','glasses','memory'}`，文件权限 `0o600`，amap url 含 key。
  - `test_notifications_to_events`：喂 fixture，得到的 `delta` 拼起来等于该次 `final_response`；高德工具调用产生 `status('正在用高德地图…')`。
  - `test_approval_approved` / `test_approval_timeout_rejects`：假 client 发 `approval/request`，`resolve_confirm(id, True)` → 回 `approved`；不理 → `confirm_timeout_s` 后回 `rejected`。
  - `test_session_id_persisted_and_new_topic`：首问后 `session.json` 有 id；`new_topic()` 后 id 变化。
  - `test_prompt_prefix_only_first_turn`。
- [ ] **Step 3: 跑测试，预期 FAIL。**
- [ ] **Step 4: 实现。**
- [ ] **Step 5: 测试 PASS。**
- [ ] **Step 6: 在 Mac mini 冒烟**：`uv run python scripts/smoke.py`（用 `HarnessBrain` 直接问两轮）：第一轮「记住我最喜欢的咖啡是燕麦拿铁」，`new_topic()`，第二轮「我最喜欢什么咖啡」→ 回答含「燕麦拿铁」。再问「西湖断桥怎么走」（带一个杭州的假定位）→ 事件里有 `navigate`。
- [ ] **Step 7: 验证 MCP 调用会不会触发审批**：把观察结果写进 spec 的「安全」一节。若高德等 MCP 调用不走审批：这一版接的都是只读的查询类服务，记录即可，不改代码。
- [ ] **Step 8: 提交** `"Harness 大脑：会话、流式、审批、MCP 配置"`（不提交含 key 的补丁文件）

### Task 4: Mac mini 部署（Node、key、常驻、新隧道）

**Files:**
- Create: `assistant-relay/deploy/install.sh`（幂等）、`deploy/com.opcx.assistant-relay.plist`、`deploy/com.opcx.assistant-tunnel.plist`、`deploy/tunnel.yml.template`、`deploy/README.md`

**Interfaces:**
- Consumes: `relay.main`
- Produces: `https://glass.llamaindex.chat/v1/health` 在公网可达

- [ ] **Step 1: Node**：在 mini 上装 Node 20 LTS 到用户目录（官方 darwin-arm64 tarball 解压到 `~/assistant/node`，不需要 sudo），确认 `~/assistant/node/bin/npx -y @modelcontextprotocol/server-memory@2.2.3 --help` 能启动。
- [ ] **Step 2: 用户写入 DeepSeek key**：给用户这条命令，让用户自己在 mini 上运行（不回显、不进历史）：
  ```bash
  ssh mini-remote 'read -rs "k?粘贴新的 DeepSeek Key 后回车: " && umask 077 && mkdir -p ~/assistant && touch ~/assistant/.env && grep -v "^DEEPSEEK_API_KEY=" ~/assistant/.env > ~/assistant/.env.tmp; echo "DEEPSEEK_API_KEY=$k" >> ~/assistant/.env.tmp && mv ~/assistant/.env.tmp ~/assistant/.env && echo 已写入'
  ```
  然后由 `install.sh` 追加 `RELAY_TOKEN`（`openssl rand -hex 32`）、`AMAP_KEY`（从 MacBook 的 `~/.claude.json` 里 amap url 读出，经 ssh 管道写入，不打印）、`DSH_HOME`、`WORKSPACE`、`STATE_DIR`。
- [ ] **Step 3: 同步代码并安装**：`rsync -a --exclude .venv --exclude state assistant-relay/ mini-remote:assistant/relay/`，mini 上 `uv sync --frozen`。
- [ ] **Step 4: 中转站常驻**：LaunchAgent `com.opcx.assistant-relay`（`RunAtLoad`、`KeepAlive`，日志 `~/Library/Logs/assistant-relay/`），`launchctl bootstrap gui/$(id -u)`。验证：mini 上 `curl -s -H "Authorization: Bearer $RELAY_TOKEN" 127.0.0.1:8787/v1/health` → `{"ok":true,...}`；`curl 127.0.0.1:8787/v1/health` → 401。
- [ ] **Step 5: 新隧道**（在 MacBook 上，用已有 `~/.cloudflared/cert.pem`）：`cloudflared tunnel create glass-assistant`，`cloudflared tunnel route dns glass-assistant glass.llamaindex.chat`；把新隧道凭据 JSON `scp` 到 mini 的 `~/assistant/tunnel/`（权限 600）；`tunnel.yml` 只有 `glass.llamaindex.chat → http://127.0.0.1:8787` 和兜底 `http_status:404`；LaunchAgent `com.opcx.assistant-tunnel` 用 `~/.remote-access/cloudflared` 二进制（只读使用，不改该目录任何文件）。
- [ ] **Step 6: 公网验证**（从 MacBook）：`curl -s https://glass.llamaindex.chat/v1/health` → 401 的 JSON（**不是** Cloudflare Access 登录页；若是登录页，说明该子域被 Access 覆盖，停下来告诉用户）；带口令 → 200。`curl https://glass.llamaindex.chat/mcp` → 404。确认 `ssh mini-remote true` 仍然正常。
- [ ] **Step 7: 重启测试**：mini 上 `launchctl kickstart -k` 两个任务，30 秒内公网 health 恢复。
- [ ] **Step 8: 提交** `"Mac mini 部署脚本：常驻中转站与独立隧道"`

### Task 5: 联网试探包（关卡：过了才做 Task 6）

**Files:**
- Create: `deepseek-assistant/app.json`、`deepseek-assistant/package.json`、`deepseek-assistant/AGENTS.md`、`deepseek-assistant/app.js`、`deepseek-assistant/pages/index/index.ink`、`deepseek-assistant/lib/config.js`（`RELAY_URL = 'https://glass.llamaindex.chat'`、`RELAY_TOKEN`）
- Modify: `.gitignore`（忽略 `deepseek-assistant/lib/config.js`），提交 `deepseek-assistant/lib/config.example.js`

**Interfaces:**
- Produces: `lib/config.js` 导出 `RELAY_URL`, `RELAY_TOKEN`（Task 6 沿用）

- [ ] **Step 1:** 页面打开即 `fetch(RELAY_URL + '/v1/health', {headers:{Authorization:'Bearer '+RELAY_TOKEN}, timeout: 8000})`，显示「已连接 · Harness <版本>」或「连不上：<原因>」；单击重试。`RELAY_TOKEN` 从 mini 的 `.env` 经 ssh 读出写入 `config.js`，不打印。
- [ ] **Step 2:** `aix check ./deepseek-assistant` 通过；`aix preview ./deepseek-assistant --dev` 里显示「已连接」。
- [ ] **Step 3: 用户装到眼镜**（按 `.claude/skills/update-glasses` 的步骤：Studio 本地导入 → AIX 打包「DeepSeek 助手」→ 手机更新资源包 →「乐奇，打开 DeepSeek 助手」）。请用户分别在家里 Wi-Fi 和手机热点下看一次。
- [ ] **Step 4: 判定**：两种网络都显示「已连接」→ 继续 Task 6。连不上 → 停下，和用户一起去 Rokid 开发者后台报备 `glass.llamaindex.chat`，再测。
- [ ] **Step 5: 提交** `"DeepSeek 助手：联网试探包"`

### Task 6: 眼镜端完整应用

**Files:**
- Create: `deepseek-assistant/lib/sse.js`, `lib/speech-text.js`, `lib/flow.js`
- Modify: `deepseek-assistant/pages/index/index.ink`, `deepseek-assistant/app.json`（`permissions: ["RECORD_AUDIO", "GEOLOCATION"]`）
- Test: `tools/check-assistant.mjs`（node 直接 import `lib/*.js`）

**Interfaces:**
- Consumes: 事件协议、`lib/config.js`
- Produces（纯函数 / 纯状态机，便于 node 测试）：
  - `sse.createParser(onEvent: (obj) => void) -> { push(chunk: string): void, end(): void }`：处理跨块断行、`\r\n`、空行、非 JSON 行忽略
  - `speechText.stripMarkdown(md: string) -> string`；`speechText.splitSentences(buffer: string) -> { sentences: string[], rest: string }`（按 `。！？；\n` 和 `.!?` 切，`rest` 留未完句）；`speechText.shouldSend(text: string) -> boolean`（去空白和标点后非空）；`speechText.isNewTopic(text) -> boolean`（含「新话题」或「换个话题」）
  - `flow.createFlow() -> { state, reduce(action) -> effects[] }`：状态 `idle | listening | thinking | answering | confirming | navigating-confirm | error`；action：`wake`、`tap`、`swipeDown`、`heard{text}`、`event{...协议事件}`、`tick{now}`、`netError{message}`；effects：`startListening`、`stopSpeaking`、`abortAsk`、`ask{text}`、`newTopic`、`speak{text}`、`sendConfirm{id, approve}`、`startNavigation{destination, travel_mode, name}`、`show{...}`。确认类状态记录 `deadline = now + 30000`。

- [ ] **Step 1: 写失败测试 `tools/check-assistant.mjs`**（风格同 `tools/check-dodge.mjs`，`node:assert/strict`）：
  - SSE：`'data: {"type":"delta","text":"你"}\n\nda'` + `'ta: {"type":"done","text":"你"}\n\n'` 分两块 push → 两个事件；乱码行忽略。
  - `stripMarkdown('**10 点**开会\n- 带电脑')` → `'10 点开会\n带电脑'`。
  - `splitSentences('你好。今天')` → `{sentences:['你好。'], rest:'今天'}`。
  - `shouldSend('')`、`shouldSend('。')`、`shouldSend('  ')` 为 false；`shouldSend('你好')` 为 true。
  - 流程：`idle --tap--> listening`（effect `startListening`）；`heard{'明天下雨吗'}` → `thinking` + `ask`；`heard{'换个话题'}` → `newTopic`，不 `ask`；`heard{''}` → 回 `idle`；`answering` 时 `tap` → `stopSpeaking` + `abortAsk` → `idle`；`event{confirm}` → `confirming` + `speak`；`confirming` 中 `tap` → `sendConfirm{approve:true}`，`swipeDown` → `approve:false`；`tick` 超过 deadline → `approve:false`；`event{navigate}` → `navigating-confirm`，`tap` → `startNavigation`；`netError` → `error` 状态显示该文字；`wake` 在任何非确认状态等同 `tap` 开始听。
- [ ] **Step 2: `node tools/check-assistant.mjs`，预期 FAIL。**
- [ ] **Step 3: 实现 `lib/*.js`**（ES 模块，不依赖任何运行时全局）。
- [ ] **Step 4: 测试 PASS。**
- [ ] **Step 5: 接页面 `index.ink`**：把 effects 落到运行时 API：
  - `startListening`：`new SpeechRecognition()`，`lang='zh-CN'`，`interimResults=true`（中间结果只显示不发送），`onresult` 取最终结果 → `heard`；`onerror`/无结果 → `heard{''}`。
  - `ask`：先 `navigator.geolocation.getCurrentPosition`（`timeout: 3000, maximumAge: 120000`，失败就不带），再 `fetch(POST /v1/ask, {signal, timeout: 130000})`，`response.body.pipeThrough(new TextDecoderStream())` 喂 `sse.push`；409/429 的 `detail` 和网络错误 → `netError`。
  - `speak`：`speechSynthesis.synthesize(utterance)` + `new SpeechAudioPlayer(task)` 播放，按 `splitSentences` 逐句排队；`stopSpeaking` 对当前播放器 `stop()` 并清队列（确切构造与方法按 `.claude/skills/aiui-dev/references/apis/ai.md` 的 `SpeechAudioPlayer` 一节）。
  - `startNavigation`：`navigator.maps.getCapabilities()`，`travel_mode` 不支持时取 `travelModes[0]`；都不支持 → 显示并播报「这副眼镜不支持导航」。
  - 按键：`onKeyUp` 里 `Enter` → `tap`，`ArrowDown` → `swipeDown`（确认态才 `preventDefault`，其他状态保留默认滚动）；`onVoiceWakeup(e)` → `e.preventDefault()` + `wake`。
  - 每秒 `tick`（只在确认态），`onUnload` 清理识别、播放、定时器、fetch。
  - 画面：单色绿，三种状态按 spec 的草图；回答用 `<streamdown>`。
- [ ] **Step 6:** `aix check ./deepseek-assistant` 通过；`aix preview ./deepseek-assistant --dev`：预览里没有真语音，页面在预览环境（`SpeechRecognition` 不可用时）显示一个调试输入框代替识别，走通「提问 → 流式回答 → 确认 → 导航确认」。
- [ ] **Step 7: 提交** `"DeepSeek 助手：眼镜端完整应用"`

### Task 7: 真机验收与文档

**Files:**
- Modify: `README.md`（新增「DeepSeek 助手」一节：是什么、怎么装、怎么用、Mac mini 上怎么加 MCP、怎么换口令）
- Modify: `docs/superpowers/specs/2026-12-08-glasses-deepseek-assistant-design.md`（把真机结论写回「已知约束」）

- [ ] **Step 1:** 用户按 update-glasses 步骤装新包。
- [ ] **Step 2: 真机清单**（请用户逐项试，结果记进 spec）：唤醒「乐奇」能否被应用拦下而不弹系统助手；识别准不准；播报顺不顺、单击能否打断；4G 下从说完到开始回答的秒数；问「附近的咖啡店」→ 高德结果合理；「去第一家」→ 确认后系统导航启动；关掉应用再开，问「我喜欢什么咖啡」能答上；支持哪几种出行方式；二代上 `Enter`/`ArrowDown` 编码是否如预期。
- [ ] **Step 3:** 根据真机结论修正（改编码、改提示文案等），重跑 `node tools/check-assistant.mjs`、`aix check`。
- [ ] **Step 4: 提交** `"DeepSeek 助手：真机验收记录与使用说明"`
