// 在电脑上用 node 跑一遍 躲方块 的游戏逻辑（不需要眼镜和 Studio）。
// 用法：node tools/check-dodge.mjs
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const src = readFileSync(new URL('../dodge-blocks/pages/index/index.ink', import.meta.url), 'utf8');
const script = src.match(/<script setup>([\s\S]*?)<\/script>/)[1]
  .replace('export default', 'globalThis.__page =');

function makePage({ random = Math.random } = {}) {
  let now = 0;
  const timers = new Map();
  let nextId = 1;
  const store = {};
  const ctx = {
    Math, String, Number, Array, Boolean,
    Date: { now: () => now },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    setInterval: (fn, ms) => { const id = nextId++; timers.set(id, { fn, ms, due: now + ms }); return id; },
    clearInterval: (id) => timers.delete(id),
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  const def = ctx.__page;
  const page = Object.create(def);
  page.data = { ...def.data };
  page.setData = (patch) => Object.assign(page.data, patch);
  page.onLoad();
  page.random = random;
  return {
    page,
    store,
    advance(ms) {
      const end = now + ms;
      for (;;) {
        let next = null;
        for (const [id, t] of timers) if (t.due <= end && (!next || t.due < next[1].due)) next = [id, t];
        if (!next) break;
        now = next[1].due;
        next[1].due += next[1].ms;
        next[1].fn();
      }
      now = end;
    },
    // 当作和上一次滑动隔得够久（不拨时钟，免得方块趁机多掉几格）
    key(code) { page.lastSwipe = { dir: 0, at: -1e9 }; page.onKeyUp({ code }); },
    keyNoWait(code) { page.onKeyUp({ code }); },
    keyEvent(code) { const e = { code, prevented: false, preventDefault() { this.prevented = true; } }; page.onKeyUp(e); return e; },
    timerCount: () => timers.size,
  };
}

function cellOf(page, r, l) {
  return page.data.rows[r].cells[l];
}

function board(page) {
  const lines = [];
  for (let r = 0; r < 7; r += 1) {
    lines.push([0, 1, 2].map((l) => ({ block: '■', empty: '·' })[cellOf(page, r, l).k] || cellOf(page, r, l).t).join(' '));
  }
  return lines.join('\n');
}

// 1. 初始状态
{
  const g = makePage();
  assert.equal(g.page.data.message, '单击开始');
  assert.equal(cellOf(g.page, 6, 1).t, '▲');
  assert.equal(g.timerCount(), 0);
  console.log('✓ 初始：玩家在中间，等单击');
}

// 1b. 推广语只在开始和结束画面出现
{
  const g = makePage();
  assert.equal(g.page.data.promo1, '欢迎加入社区共创AI时代');
  assert.equal(g.page.data.promo2, '小程序搜索：你好OPC');
  g.key('Enter');
  assert.equal(g.page.data.promo1, '');
  assert.equal(g.page.data.promo2, '');
  g.key('Enter');
  assert.equal(g.page.data.promo1, '', '暂停时不显示');
  g.key('Enter');
  g.advance(60_000);
  assert.equal(g.page.state, 'over');
  assert.equal(g.page.data.promo2, '小程序搜索：你好OPC');
  console.log('✓ 推广语：开始、结束显示，玩和暂停时不显示');
}

// 1c. 游戏接管的键屏蔽系统默认动作，返回键不拦；棋盘 7 排 3 列
{
  const g = makePage();
  assert.equal(g.keyEvent('Enter').prevented, true);
  assert.equal(g.keyEvent('ArrowDown').prevented, true);
  assert.equal(g.keyEvent('ArrowLeft').prevented, true);
  assert.equal(g.keyEvent('Backspace').prevented, false);
  assert.equal(g.keyEvent('GlobalHook').prevented, false);
  assert.equal(g.page.data.rows.length, 7);
  assert.ok(g.page.data.rows.every((row) => row.cells.length === 3));
  assert.equal(g.page.data.rows[6].cls, 'row ground');
  console.log('✓ 按键默认动作：游戏键已拦截，返回键放行；棋盘 7×3');
}

// 2. 一次滑动发两个编码只移动一格；左右到边界停住
{
  const g = makePage();
  g.key('Enter');
  g.keyNoWait('ArrowRight'); g.keyNoWait('ArrowDown');
  assert.equal(g.page.lane, 2, '成对编码只算一次');
  g.key('ArrowDown');
  assert.equal(g.page.lane, 2, '右边界停住');
  g.key('ArrowUp'); g.keyNoWait('ArrowLeft');
  assert.equal(g.page.lane, 1);
  g.key('ArrowLeft'); g.key('ArrowLeft');
  assert.equal(g.page.lane, 0);
  console.log('✓ 滑动：成对编码去重、边界停住');
}

// 3. 暂停 / 继续 / 切后台
{
  const g = makePage();
  g.key('Enter');
  g.key('Enter');
  assert.equal(g.page.state, 'paused');
  assert.equal(g.timerCount(), 0);
  g.key('Enter');
  assert.equal(g.page.state, 'playing');
  g.page.onHide();
  assert.equal(g.page.state, 'paused');
  console.log('✓ 暂停、继续、双击切后台自动暂停');
}

// 4. 不动就一定会撞（方块落到中间道时），撞后计最高分，单击重来
{
  let seed = 1;
  const g = makePage({ random: () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; } });
  g.key('Enter');
  g.advance(60_000);
  assert.equal(g.page.state, 'over', '一直不动应该撞上');
  assert.equal(cellOf(g.page, 6, 1).k, 'crash');
  const best = g.page.bestScore;
  assert.equal(g.store['dodge-blocks-best'], String(best));
  console.log(`✓ 不动会撞：${g.page.score} 分，最高分已保存\n${board(g.page)}`);
  g.key('Enter');
  assert.equal(g.page.state, 'playing');
  assert.equal(g.page.score, 0);
  assert.equal(cellOf(g.page, 6, 1).t, '▲');
  console.log('✓ 单击重来');
}

// 5. 每一排都留路，而且只隔一排出方块；自动躲避能一直玩下去并逐渐加速
{
  let seed = 7;
  const g = makePage({ random: () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; } });
  g.key('Enter');
  for (let i = 0; i < 400; i += 1) {
    // 看倒数第二排（下一格会落到玩家这排），提前躲到空道
    const danger = g.page.grid[5];
    if (danger[g.page.lane]) {
      const free = [0, 1, 2].filter((l) => !danger[l])
        .sort((a, b) => Math.abs(a - g.page.lane) - Math.abs(b - g.page.lane))[0];
      while (g.page.lane !== free) g.key(free > g.page.lane ? 'ArrowDown' : 'ArrowUp');
    }
    for (const row of g.page.grid) assert.ok(row.filter(Boolean).length <= 2, '每排最多堵两条道');
    g.advance(g.page.interval);
    assert.equal(g.page.state, 'playing', `第 ${i} 步不该撞`);
  }
  assert.ok(g.page.score > 150, `分数 ${g.page.score}`);
  assert.equal(g.page.interval, 220, '最后应到最快速度');
  console.log(`✓ 自动躲避玩 400 格不死：${g.page.score} 分，速度到 ${g.page.interval}ms 一格`);
}

console.log('\n全部通过');
