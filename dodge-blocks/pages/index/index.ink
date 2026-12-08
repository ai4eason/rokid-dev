<script def>
{
  "navigationBarTitleText": "躲方块"
}
</script>

<script setup>
// 躲方块 v1：三条车道，方块从上往下掉，玩家在最下面一排左右躲。
// 操作：单击触控板 = 开始 / 暂停 / 继续 / 重来；前滑 = 右移，后滑 = 左移。
// 画面只用 {{ }} 文字绑定和 setData，不依赖 canvas，按键测试里这些都在真机上验证过。

const LANES = 3;
const ROWS = 7; // 第 0 行在最上面，第 ROWS-1 行是玩家所在的一排
const START_INTERVAL = 600; // 毫秒一格
const MIN_INTERVAL = 220;
const SPEEDUP_EVERY = 5; // 每得 5 分加速一次
const SPEEDUP_STEP = 40;
// 一次滑动真机会连发两个编码（ArrowRight+ArrowDown 或 ArrowLeft+ArrowUp），
// 同方向在这段时间内只算一次。
const SWIPE_DEDUP_MS = 180;
const BEST_KEY = 'dodge-blocks-best';

// 社区推广语：只在开始和结束画面显示，玩的时候不打扰。
const PROMO_LINE1 = '欢迎加入社区共创AI时代';
const PROMO_LINE2 = '小程序搜索：你好OPC';

const PLAYER = '▲';
const CRASH = '✕';

const RIGHT_CODES = ['ArrowDown', 'ArrowRight'];
const LEFT_CODES = ['ArrowUp', 'ArrowLeft'];

function emptyRow() {
  return new Array(LANES).fill(false);
}

function loadBest() {
  try {
    return Number(localStorage.getItem(BEST_KEY)) || 0;
  } catch (error) {
    return 0;
  }
}

function saveBest(value) {
  try {
    localStorage.setItem(BEST_KEY, String(value));
  } catch (error) {
    // 存不了就只在这次打开里记着
  }
}

// 生成新的一排：每隔一排出一次方块，最多堵两条道，保证一定有路可走。
function makeRow(spawn, random) {
  const row = emptyRow();
  if (!spawn) return row;
  const count = random() < 0.4 ? 2 : 1;
  const lanes = [0, 1, 2];
  for (let i = 0; i < count; i += 1) {
    const pick = Math.floor(random() * lanes.length);
    row[lanes[pick]] = true;
    lanes.splice(pick, 1);
  }
  return row;
}

export default {
  data: {
    // rows[r].cells[l].k：empty / block / player / crash；t 是格子里的字
    rows: [],
    score: '0',
    best: '最高 0',
    message: '单击开始',
    hint: '前滑右移 · 后滑左移',
    promo1: '',
    promo2: '',
  },

  onLoad() {
    this.random = Math.random;
    this.timer = null;
    this.bestScore = loadBest();
    this.lastSwipe = { dir: 0, at: 0 };
    this.reset();
    this.state = 'ready'; // ready | playing | paused | over
    this.render();
  },

  onHide() {
    // 双击触控板会切到后台，回来时停在暂停状态。
    if (this.state === 'playing') this.pause();
  },

  onUnload() {
    this.stopTimer();
  },

  // 官方文档：Enter / 方向键在 onKeyUp 之后有系统默认动作（激活焦点、滚动页面），
  // 游戏自己处理的键要 preventDefault。Backspace 不拦，留给系统返回。
  onKeyUp(event) {
    const code = event && event.code;
    let handled = true;
    if (code === 'Enter') {
      this.onTap();
    } else if (RIGHT_CODES.includes(code)) {
      this.onSwipe(1);
    } else if (LEFT_CODES.includes(code)) {
      this.onSwipe(-1);
    } else {
      handled = false;
    }
    if (handled && event.preventDefault) event.preventDefault();
  },

  onTap() {
    if (this.state === 'playing') {
      this.pause();
    } else if (this.state === 'paused') {
      this.resume();
    } else {
      this.start();
    }
  },

  onSwipe(dir) {
    const now = Date.now();
    if (this.lastSwipe.dir === dir && now - this.lastSwipe.at < SWIPE_DEDUP_MS) return;
    this.lastSwipe = { dir, at: now };
    if (this.state !== 'playing') return;
    const next = Math.max(0, Math.min(LANES - 1, this.lane + dir));
    if (next === this.lane) return;
    this.lane = next;
    if (this.grid[ROWS - 1][this.lane]) {
      this.gameOver();
      return;
    }
    this.render();
  },

  reset() {
    this.grid = [];
    for (let r = 0; r < ROWS; r += 1) this.grid.push(emptyRow());
    this.lane = 1;
    this.score = 0;
    this.ticks = 0;
    this.interval = START_INTERVAL;
    this.crashed = false;
  },

  start() {
    this.reset();
    this.state = 'playing';
    this.render();
    this.startTimer();
  },

  pause() {
    this.state = 'paused';
    this.stopTimer();
    this.render();
  },

  resume() {
    this.state = 'playing';
    this.render();
    this.startTimer();
  },

  startTimer() {
    this.stopTimer();
    this.timer = setInterval(() => this.step(), this.interval);
  },

  stopTimer() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  },

  // 走一格：整体往下移一排，顶上补一排新的。
  step() {
    if (this.state !== 'playing') return;
    this.ticks += 1;
    const passed = this.grid.pop();
    this.grid.unshift(makeRow(this.ticks % 2 === 0, this.random));
    if (passed.some(Boolean)) {
      this.score += 1;
      if (this.score % SPEEDUP_EVERY === 0 && this.interval > MIN_INTERVAL) {
        this.interval = Math.max(MIN_INTERVAL, this.interval - SPEEDUP_STEP);
        this.startTimer();
      }
    }
    if (this.grid[ROWS - 1][this.lane]) {
      this.gameOver();
      return;
    }
    this.render();
  },

  gameOver() {
    this.state = 'over';
    this.crashed = true;
    this.stopTimer();
    if (this.score > this.bestScore) {
      this.bestScore = this.score;
      saveBest(this.bestScore);
    }
    this.render();
  },

  cell(r, l) {
    const id = `${r}-${l}`;
    if (r === ROWS - 1 && l === this.lane) {
      return this.crashed ? { id, k: 'crash', t: CRASH } : { id, k: 'player', t: PLAYER };
    }
    return this.grid[r][l] ? { id, k: 'block', t: '' } : { id, k: 'empty', t: '' };
  },

  render() {
    const patch = { rows: [] };
    for (let r = 0; r < ROWS; r += 1) {
      const cells = [];
      for (let l = 0; l < LANES; l += 1) cells.push(this.cell(r, l));
      patch.rows.push({ id: `r${r}`, cls: r === ROWS - 1 ? 'row ground' : 'row', cells });
    }
    patch.score = String(this.score);
    patch.best = `最高 ${this.bestScore}`;
    if (this.state === 'ready') {
      patch.message = '单击开始';
    } else if (this.state === 'paused') {
      patch.message = '暂停 · 单击继续';
    } else if (this.state === 'over') {
      patch.message = `撞了！${this.score} 分 · 单击重来`;
    } else {
      patch.message = '';
    }
    const showPromo = this.state === 'ready' || this.state === 'over';
    patch.promo1 = showPromo ? PROMO_LINE1 : '';
    patch.promo2 = showPromo ? PROMO_LINE2 : '';
    this.setData(patch);
  },
};
</script>

<page>
  <view class="container">
    <view class="top">
      <text class="score">{{ score }}</text>
      <text class="best">{{ best }}</text>
    </view>
    <view class="board">
      <view class="{{ item.cls }}" ink:for="{{ rows }}" ink:key="id">
        <view class="cell" ink:for="{{ item.cells }}" ink:key="id">
          <view class="mark {{ item.k }}">
            <text class="glyph">{{ item.t }}</text>
          </view>
        </view>
      </view>
    </view>
    <text class="message">{{ message }}</text>
    <text class="hint">{{ hint }}</text>
    <text class="promo">{{ promo1 }}</text>
    <text class="promo">{{ promo2 }}</text>
  </view>
</page>

<style>
/* 官方单色绿屏规范：画布 480x352，安全边距 16/12px；黑色 = 透明 */
.container {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100vh;
  padding: 12px 16px;
}

.top {
  display: flex;
  flex-direction: row;
  align-items: flex-end;
  justify-content: space-between;
  width: 50vw;
  margin-bottom: 4px;
}

.score {
  color: #40ff5e;
  font-size: 22px;
  font-weight: 500;
}

.best {
  color: rgba(64, 255, 94, 0.72);
  font-size: 12px;
}

.board {
  display: flex;
  flex-direction: column;
  border-left: 2px solid rgba(64, 255, 94, 0.72);
  border-right: 2px solid rgba(64, 255, 94, 0.72);
}

.row {
  display: flex;
  flex-direction: row;
}

.ground {
  border-top: 1px dashed rgba(64, 255, 94, 0.48);
}

.cell {
  width: 16vw;
  height: 7vh;
  display: flex;
  align-items: center;
  justify-content: center;
}

.mark {
  width: 70%;
  height: 76%;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 2px;
}

/* 方块：低亮度填充 + 亮边，看得清又不刺眼 */
.block {
  background-color: rgba(64, 255, 94, 0.48);
  border: 1px solid #40ff5e;
}

.glyph {
  color: #40ff5e;
  font-size: 18px;
  font-weight: 500;
}

.message {
  color: #40ff5e;
  font-size: 16px;
  font-weight: 500;
  margin-top: 6px;
  height: 22px;
}

.hint {
  color: rgba(64, 255, 94, 0.48);
  font-size: 11px;
  height: 15px;
}

/* 固定高度：玩的时候文字清空，棋盘位置不跳 */
.promo {
  color: rgba(64, 255, 94, 0.72);
  font-size: 12px;
  height: 16px;
  line-height: 16px;
}
</style>
