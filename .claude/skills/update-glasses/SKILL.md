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

### 已有智能体怎么更新代码（还没验证，第一次做时试出来并改这里）

智能体的「更多操作」菜单只有：上传云端、覆盖本地、本地导入、重命名、删除，**没有「从 GitHub 重新同步」**。候选办法，按优先级：
1. 「真机调试」页的「直接上传AIX包」：本地 `aix pack ./dodge-blocks` 打出 .aix，用 `file_upload` 直接喂给页面里的 `input[type=file]`（先屏蔽弹窗）。要确认上传后 Agent ID 不变。
2. 「代码」页在线改文件。
3. 再做一次 GitHub 导入：会新建一个智能体（新 Agent ID），旧的要删掉，眼镜上的名字可能重复，最后手段。

现有智能体：躲方块，Agent ID `5ce0de80160b4186837a023b0cb36871`，1.0.1 于 2026-12-07 打包。

## 3. 用户在手机上做（Claude 做不了）

Rokid AI App → 设置 → 开发者选项 → AIUI → 更新眼镜资源包，等「智能体资源包下载成功」，对眼镜说「打开躲方块」。

## 有开发线时

`aix install ./dodge-blocks` 直接经 ADB 装到眼镜，可跳过 1～3 步（只在这副眼镜上有效）。要专用开发线，二代能用哪根官方没说，见 `docs/开发线-调研.md`。
