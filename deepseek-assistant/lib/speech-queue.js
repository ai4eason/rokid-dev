// 逐句播报队列：念当前句时提前合成下一句；按合成结果给出的真实时长判断念完，不按字数估。
// synthesize(text) -> Promise<task>（task.finished -> { duration } 秒，task.abort()）
// makePlayer(task) -> player（play / stop / destroy / currentTime 秒 / paused）
// onIdle()：队列全部念完（被 stop 打断不算）

const TICK_MS = 50;
const SLACK_MS = 800; // currentTime 读不到时，按时长再多等这么久
const FALLBACK_MS_PER_CHAR = 250; // 连时长都拿不到时的兜底估计

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function createSpeechQueue({ synthesize, makePlayer, onIdle = () => {} }) {
  let texts = [];
  let next = null; // 提前开始合成的下一句 { text, promise }
  let player = null;
  let gen = 0;

  const start = (text) => {
    const promise = Promise.resolve().then(() => synthesize(text));
    promise.catch(() => {}); // 失败在轮到它时再处理
    return { text, promise };
  };

  const prefetch = () => {
    if (!next && texts.length) next = start(texts.shift());
  };

  const discard = (item) => {
    if (item) item.promise.then((t) => t && t.abort && t.abort()).catch(() => {});
  };

  async function waitUntilDone(p, task, text, token) {
    const t0 = Date.now();
    let duration = null;
    task.finished.then((r) => { duration = r && typeof r.duration === 'number' ? r.duration : null; }, () => {});
    for (;;) {
      if (token !== gen) return;
      prefetch(); // 念的时候来的新句子也提前合成
      const elapsed = Date.now() - t0;
      if (duration !== null) {
        const cur = p.currentTime;
        if (typeof cur === 'number' && cur > 0 && cur >= duration - 0.05) return;
        if (elapsed >= duration * 1000 + SLACK_MS) return;
      } else if (elapsed >= 1500 + text.length * FALLBACK_MS_PER_CHAR) {
        return;
      }
      await sleep(TICK_MS);
    }
  }

  async function run(token) {
    for (;;) {
      if (token !== gen) return;
      const item = next || (texts.length ? start(texts.shift()) : null);
      next = null;
      if (!item) {
        queue.busy = false;
        onIdle();
        return;
      }
      let task;
      try {
        task = await item.promise;
      } catch (e) {
        continue; // 合成失败就跳过这一句
      }
      if (token !== gen) { discard({ promise: Promise.resolve(task) }); return; }
      const p = makePlayer(task);
      player = p;
      try {
        p.play();
        prefetch();
        await waitUntilDone(p, task, item.text, token);
      } catch (e) {
        // 播放出错就跳过
      }
      try { p.destroy(); } catch (e) { /* 已结束 */ }
      if (player === p) player = null;
    }
  }

  const queue = {
    busy: false,
    enqueue(text) {
      texts.push(text);
      if (!queue.busy) {
        queue.busy = true;
        run(gen);
      }
    },
    stop() {
      gen += 1;
      texts = [];
      discard(next);
      next = null;
      if (player) {
        try { player.stop(); player.destroy(); } catch (e) { /* 已结束 */ }
        player = null;
      }
      queue.busy = false;
    },
  };
  return queue;
}
