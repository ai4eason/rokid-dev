# rokid-dev

在 Rokid Glasses（乐奇二代）上开发的小东西。之前的按键、录像测试在 `~/Projects/眼镜测评/乐奇二代/`。

## 躲方块（`dodge-blocks/`）

一个 AIUI 智能体小游戏：三条车道，方块从上往下掉，在最下面一排左右躲。

- 单击触控板：开始 / 暂停 / 继续 / 重来
- 前滑：右移；后滑：左移（真机上哪个方向对应哪个编码还没逐个确认，反了就把 `index.ink` 里 `RIGHT_CODES` 和 `LEFT_CODES` 对调）
- 双击会切到后台，游戏自动暂停
- 每躲过一排得 1 分，每 5 分加速一次（600ms 一格，最快 220ms 一格）；最高分记在 `localStorage`，用不了就只在本次打开里记着

- 开始和结束画面底部有两行社区推广语（「欢迎加入社区共创AI时代」「小程序搜索：你好OPC」），玩和暂停时不显示；改文字在 `index.ink` 顶部的 `PROMO_LINE1` / `PROMO_LINE2`

画面只用了文字绑定 `{{ }}`、`setData`、`setInterval`、`onKeyUp`，这些在按键测试里都已在真机上用过，没有用 canvas。

### 在电脑上检查和预览

官方命令行 `aix`（`npm install -g @yodaos-pkg/aix-cli`）已装好；官方 `aiui-dev` Skill 装在 `.claude/skills/aiui-dev`。

```bash
node tools/check-dodge.mjs          # 游戏逻辑测试
aix check ./dodge-blocks            # 官方静态检查
aix preview ./dodge-blocks --dev    # 浏览器预览（480×352，和眼镜屏一样），改代码自动刷新
```

有开发线时还能 `aix install ./dodge-blocks` 直接装到眼镜，跳过 Studio。

### 装到眼镜上（不用开发线）

1. 打开 AIUI Studio：https://aiui.rokid.com/ ，登录和手机 Rokid AI App 同一个账号。
2. 「本地导入」，选 `~/Projects/rokid-dev/dodge-blocks`。
3. 先在「真机模拟 → 效果预览」里点「进入」，用按键面板试：单击开始，前滑 / 后滑换道。
4. 「构建与提审」→「AIX 打包」，名称填 **躲方块**。
5. 手机 Rokid AI App → 设置 → 开发者选项 → AIUI → 更新眼镜资源包。
6. 对眼镜说「打开躲方块」。

### 真机要确认的事

- 方块和 ▲ 的大小、位置在眼镜上看着合不合适（格子用的是 `vw` / `vh`，字号 `6vh`）
- 前滑 / 后滑是不是和左右移动的直觉一致
- 600ms 一格的起始速度会不会太快或太慢

## DeepSeek 助手（`deepseek-assistant/` + `assistant-relay/`）

戴着眼镜说话的个人助手。眼镜负责听和显示（Rokid 自带的识别和播报），大脑是家里 Mac mini 上的 DeepSeek Harness，能查高德、发起眼镜导航、记住你。设计见 `docs/superpowers/specs/2026-12-08-glasses-deepseek-assistant-design.md`。

```
眼镜 ──HTTPS + 口令──> glass.llamaindex.chat（独立 Cloudflare 隧道）
     ──> Mac mini 中转站 127.0.0.1:8787 ──> Harness ──> 高德 / 眼镜能力 / 记忆 MCP
```

### 怎么用

- 「乐奇，打开 DeepSeek 助手」进入；之后说「乐奇」或单击触控板提问。
- 回答时单击 = 打断；说「换个话题」= 开新对话。
- 要确认的事（开始导航、发送 / 删除 / 付款）：单击确认，滑动或 30 秒不动 = 取消。
- 右上角显示是否连上了 Mac mini。

### Mac mini 上的东西（`~/assistant/`）

| 路径 | 是什么 |
|---|---|
| `.env` | 密钥和配置（`DEEPSEEK_API_KEY`、`RELAY_TOKEN`、`AMAP_KEY`…），不进 git |
| `relay/` | 中转站代码（从本仓库 `assistant-relay/` 同步） |
| `state/` | 当前会话 id、记忆文件 `memory.jsonl`、每日计数、Harness 补丁 |
| `dsh-home/`、`workspace/` | Harness 的数据目录和工作目录（Harness 只能写 `workspace/`） |
| `node/` | Node 与记忆 MCP |
| `tunnel/` | 助手专用隧道的配置和凭据 |

常驻任务：`com.opcx.assistant-relay`、`com.opcx.assistant-tunnel`（LaunchAgent），日志在 `~/Library/Logs/assistant-relay/`。原来的 SSH 隧道（`~/.remote-access/`）不受影响。

### 更新与维护

```bash
rsync -a --delete --exclude .venv --exclude state --exclude .env -e ssh assistant-relay/ mini-remote:assistant/relay/
ssh mini-remote 'zsh ~/assistant/relay/deploy/install.sh'
```

- 换 DeepSeek Key：在 Mac mini 上重新运行写入命令（见实施计划 Task 4 Step 2），再 `launchctl kickstart -k gui/$(id -u)/com.opcx.assistant-relay`。
- 换口令：删掉 `.env` 里的 `RELAY_TOKEN` 行，重跑 `install.sh`，再把新口令填进眼镜的 `deepseek-assistant/lib/config.js` 重新打包。
- 加别的 MCP：在 `assistant-relay/src/relay/harness_config.py` 里加一行，同步、重启。
- 电脑上检查：`cd assistant-relay && uv run pytest -q`；`node tools/check-assistant.mjs`；`aix check ./deepseek-assistant`。
