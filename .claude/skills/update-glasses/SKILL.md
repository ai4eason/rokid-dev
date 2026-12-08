---
name: update-glasses
description: 把 rokid-dev 里的 AIUI 智能体（如 dodge-blocks 躲方块）更新到 Rokid 眼镜上：本地检查 → 推到 GitHub → 在用户 Chrome 里的 AIUI Studio 导入/更新并「打包并保存」→ 提醒用户在手机 App 里更新眼镜资源包。用户说「更新到眼镜」「发到眼镜上」「重新打包」「同步到 Studio」时使用。
---

# 更新智能体到眼镜

用户不想每次自己在网页上操作。网页步骤全由 Claude 在 **Claude in Chrome** 里做；只有登录和手机端那一步要用户自己来。

## 0. 本地检查（不过不往下走）

```bash
node tools/check-dodge.mjs
aix check ./dodge-blocks
```

## 1. 推到 GitHub

仓库：`https://github.com/ai4eason/rokid-dev`（公开，用户 2026-12-07 同意公开；Studio 的 GitHub 导入没有授权入口，读不了私有仓库）。账号 ai4eason。只推本会话自己的提交（见全局规则）。

## 2. Studio 里操作（Claude in Chrome）

- 打开 `https://aiui.rokid.com/`。看到登录框就停下，请用户自己登录。
- **先用 JS 屏蔽选文件窗口**再点任何按钮：覆盖 `HTMLInputElement.prototype.click`（type=file 时不执行）、`showPicker`、`window.showOpenFilePicker`、`window.showDirectoryPicker`。绝不点「本地导入」。
- 首次导入（2026-12-07 已验证可行）：「新建智能体」右侧下拉 →「GitHub 导入」→ 地址填 `https://github.com/ai4eason/rokid-dev/tree/main/dodge-blocks` →「确认导入」。会新建一个草稿智能体，名字默认是 `ai4eason/rokid-dev`。
- 顶部「真机调试」页填：
  - 智能体名称：躲方块
  - 应用类别：娱乐
  - 意图描述：何时调起、典型说法（「打开躲方块」等）
  - 「Rokid 账号信息」除非做积分，不勾
- 点「打包并保存」（之后变成「重新打包并保存」）。成功标志：顶部「调试版本已就绪」，左侧「已同步」，版本号自动 +1。

### 上传本地 AIX 包（2026-12-08 已验证可行）

「真机调试」页里本来就挂着一个 `accept=".aix,application/octet-stream"` 的 `input[type=file]`（不用点「直接上传AIX包」按钮）：
1. 本地 `aix pack ./<目录> -o <scratchpad>/x.aix`。
2. `find` 找「AIX 打包」区里的 file-input 拿 ref → `file_upload` 喂 .aix。
3. 结果：顶部「调试版本已就绪」，版本号自动 +1，**Agent ID 不变**，权限从包里读出来；包信息弹窗（「AIX 打包」旁的 i）里的 MD5 和本地 `md5 -q x.aix` 对得上就是上去了。
4. 包里有网络/定位/麦克风权限时，下面会多出「××用途」必填框，填一句话。

注意：这样上传后，左侧显示「待上传」，「代码」页里还是旧代码 → **不要再点「重新打包并保存」**，那会用旧代码重新打包，把上传的包盖掉。

适用：已有智能体更新代码；以及**含不能进 git 的文件**（如 deepseek-assistant 的 `lib/config.js` 里的口令）的智能体——GitHub 导入拿不到这种文件。

### 新建智能体的另一条路（GitHub 导入失败时）

- GitHub 导入是 Rokid 服务器（IP 47.110.95.58，所有用户共用）去调 GitHub API，未授权限额经常用光，报「GitHub 限流或鉴权失败：API rate limit exceeded」。我们这边换不了 IP，重试也常常不行。
- 办法：「新建智能体」下拉 →「对话创建」→ 在底部输入框说「新建一个智能体，名字叫「X」，只要一个全屏页面，居中显示「加载中」四个字，其他什么都不要。」→ 约 20 秒建好一个占位智能体 → 去「真机调试」填资料，按上面的办法上传本地 AIX 包。
- 「本地导入」会开系统选目录窗口，auto 模式也会拦，不要点。

现有智能体：
- 躲方块，Agent ID `5ce0de80160b4186837a023b0cb36871`，1.0.1 于 2026-12-07 打包。
- DeepSeek 助手（目录 `deepseek-assistant`），Agent ID `f0e1d00a8937495f91bc0ce7f9398704`，1.0.1 于 2026-12-08 用本地 AIX 上传（代码页里是占位代码，见上面的注意）。打包前 `node tools/check-assistant.mjs`、`aix check ./deepseek-assistant`。

## 3. 用户在手机上做（Claude 做不了）

Rokid AI App → 设置 → 开发者选项 → AIUI → 更新眼镜资源包，等「智能体资源包下载成功」，对眼镜说「打开躲方块」。

### 手机插着电脑（USB 调试）时，Claude 可以代点（2026-12-08 验证）

- 手机：vivo V2227A（Android 13），Rokid AI 包名 `com.rokid.sprite.aiapp`。`adb devices` 能看到它才行。
- `adb shell monkey -p com.rokid.sprite.aiapp -c android.intent.category.LAUNCHER 1` 把 App 调到前台（之前停在「开发者」页的话会回到那页），`uiautomator dump` 找「Update glasses resources」的坐标再 `input tap`。结果提示是一闪而过的 toast，截不到，以用户看到的为准。
- 2026-12-08 已在这台 vivo 上给 Rokid AI 设好：后台耗电管理 →「允许后台高耗电」、自启动打开、最近任务里锁定。之前被 `com.vivo.abe`（vivo 后台管理）反复杀掉；手机还开着「省电」模式。查被杀原因：`adb shell dumpsys activity exit-info com.rokid.sprite.aiapp`。

## 有开发线时

`aix install ./dodge-blocks` 直接经 ADB 装到眼镜，可跳过 1～3 步（只在这副眼镜上有效）。要专用开发线，二代能用哪根官方没说，见 `docs/开发线-调研.md`。
