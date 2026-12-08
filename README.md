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
