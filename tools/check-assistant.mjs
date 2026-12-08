// 在电脑上用 node 跑一遍「DeepSeek 助手」眼镜端的纯逻辑（不需要眼镜和 Studio）。
// 用法：node tools/check-assistant.mjs
import assert from 'node:assert/strict';
import { createParser } from '../deepseek-assistant/lib/sse.js';
import { stripMarkdown, splitSentences, shouldSend, isNewTopic } from '../deepseek-assistant/lib/speech-text.js';
import { createFlow } from '../deepseek-assistant/lib/flow.js';
import { createSpeechQueue } from '../deepseek-assistant/lib/speech-queue.js';
import { pickRelay } from '../deepseek-assistant/lib/relay-pick.js';

let passed = 0;
const pending = [];
function test(name, fn) {
  const r = fn();
  if (r && typeof r.then === 'function') { pending.push(r.then(() => { passed += 1; console.log('ok -', name); })); return; }
  passed += 1;
  console.log('ok -', name);
}
const types = (effects) => effects.map((e) => e.type);

// ---------- SSE ----------
test('SSE 跨块断开也能拼出两个事件', () => {
  const got = [];
  const p = createParser((e) => got.push(e));
  p.push('data: {"type":"delta","text":"你"}\n\nda');
  p.push('ta: {"type":"done","text":"你"}\n\n');
  assert.deepEqual(got, [{ type: 'delta', text: '你' }, { type: 'done', text: '你' }]);
});

test('SSE 支持 \\r\\n、忽略坏行和注释', () => {
  const got = [];
  const p = createParser((e) => got.push(e));
  p.push(': ping\r\n\r\ndata: 不是json\r\n\r\ndata: {"type":"status","text":"想"}\r\n\r\n');
  assert.deepEqual(got, [{ type: 'status', text: '想' }]);
});

test('SSE end() 处理没有空行结尾的最后一条', () => {
  const got = [];
  const p = createParser((e) => got.push(e));
  p.push('data: {"type":"done","text":"好"}');
  p.end();
  assert.deepEqual(got, [{ type: 'done', text: '好' }]);
});

// ---------- 播报文字 ----------
test('stripMarkdown 去掉粗体和列表符号', () => {
  assert.equal(stripMarkdown('**10 点**开会\n- 带电脑'), '10 点开会\n带电脑');
  assert.equal(stripMarkdown('# 标题\n1. 第一\n看 [高德](https://x.y) `code`'), '标题\n第一\n看 高德 code');
});

test('splitSentences 留下没说完的半句', () => {
  assert.deepEqual(splitSentences('你好。今天'), { sentences: ['你好。'], rest: '今天' });
  assert.deepEqual(splitSentences('温度 3.5 度！好的?'), { sentences: ['温度 3.5 度！', '好的?'], rest: '' });
  assert.deepEqual(splitSentences('第一行\n第二'), { sentences: ['第一行'], rest: '第二' });
});

test('shouldSend 过滤空白和纯标点', () => {
  for (const t of ['', '。', '  ', '，。？']) assert.equal(shouldSend(t), false, t);
  assert.equal(shouldSend('你好'), true);
});

test('isNewTopic 认出新话题', () => {
  assert.equal(isNewTopic('换个话题吧'), true);
  assert.equal(isNewTopic('新话题'), true);
  assert.equal(isNewTopic('今天天气'), false);
});

// ---------- 流程 ----------
test('单击开始听，听到后提问', () => {
  const f = createFlow();
  assert.deepEqual(types(f.reduce({ type: 'tap' })), ['startListening']);
  assert.equal(f.state.mode, 'listening');
  const fx = f.reduce({ type: 'heard', text: '明天下雨吗' });
  assert.equal(f.state.mode, 'thinking');
  assert.deepEqual(fx, [{ type: 'ask', text: '明天下雨吗' }]);
  assert.equal(f.state.question, '明天下雨吗');
});

test('唤醒词等同单击开始听', () => {
  const f = createFlow();
  assert.deepEqual(types(f.reduce({ type: 'wake' })), ['startListening']);
});

test('没听清回到待命，不发请求', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  const fx = f.reduce({ type: 'heard', text: '' });
  assert.equal(f.state.mode, 'idle');
  assert.equal(types(fx).includes('ask'), false);
  assert.equal(f.state.status, '没听清，再说一次');
});

test('说换个话题只开新会话', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  const fx = f.reduce({ type: 'heard', text: '换个话题' });
  assert.deepEqual(types(fx), ['newTopic', 'speak', 'listenAfterSpeech']);
  assert.equal(f.state.mode, 'idle');
});

test('流式回答按句播报，done 用完整文字替换', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '附近咖啡' });
  assert.deepEqual(f.reduce({ type: 'event', event: { type: 'status', text: '正在用高德地图…' } }), []);
  assert.equal(f.state.status, '正在用高德地图…');
  assert.deepEqual(f.reduce({ type: 'event', event: { type: 'delta', text: '有**两家**。第' } }),
    [{ type: 'speak', text: '有两家。' }]);
  assert.equal(f.state.mode, 'answering');
  const fx = f.reduce({ type: 'event', event: { type: 'done', text: '有**两家**。第一家近' } });
  assert.deepEqual(fx, [{ type: 'speak', text: '第一家近' }, { type: 'listenAfterSpeech' }]);
  assert.equal(f.state.answer, '有**两家**。第一家近');
  assert.equal(f.state.mode, 'idle');
});

test('没有流式文字时 done 整段播报', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '你好' });
  assert.deepEqual(f.reduce({ type: 'event', event: { type: 'done', text: '你好。我在' } }),
    [{ type: 'speak', text: '你好。' }, { type: 'speak', text: '我在' }, { type: 'listenAfterSpeech' }]);
});

test('多步回答（先说「我查一下」再查工具）不会重复念', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '附近咖啡' });
  const a = f.reduce({ type: 'event', event: { type: 'delta', text: '我查一下。' } });
  const b = f.reduce({ type: 'event', event: { type: 'delta', text: '附近有两家。' } });
  const c = f.reduce({ type: 'event', event: { type: 'done', text: '附近有两家。' } });
  assert.deepEqual([...a, ...b, ...c].filter((e) => e.type === 'speak').map((e) => e.text), ['我查一下。', '附近有两家。']);
});

test('Harness 按步推整段（第二段带换行）也不重复念', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '附近咖啡' });
  const a = f.reduce({ type: 'event', event: { type: 'delta', text: '我查一下' } });
  const b = f.reduce({ type: 'event', event: { type: 'delta', text: '\n附近有两家。第一家近' } });
  const c = f.reduce({ type: 'event', event: { type: 'done', text: '附近有两家。第一家近' } });
  assert.deepEqual([...a, ...b, ...c].filter((e) => e.type === 'speak').map((e) => e.text), ['我查一下', '附近有两家。', '第一家近']);
});

test('回答中单击打断', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '讲个故事' });
  f.reduce({ type: 'event', event: { type: 'delta', text: '从前' } });
  assert.deepEqual(types(f.reduce({ type: 'tap' })), ['stopSpeaking', 'abortAsk']);
  assert.equal(f.state.mode, 'idle');
});

test('回答中说唤醒词：打断并开始听', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '讲个故事' });
  assert.deepEqual(types(f.reduce({ type: 'wake' })), ['stopSpeaking', 'abortAsk', 'startListening']);
  assert.equal(f.state.mode, 'listening');
});

function toConfirm(f, now = 1000) {
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '发邮件' });
  return f.reduce({ type: 'event', now, event: { type: 'confirm', id: 'c1', summary: '发邮件给老王' } });
}

test('确认：播报并等单击', () => {
  const f = createFlow();
  const fx = toConfirm(f);
  assert.equal(f.state.mode, 'confirming');
  assert.deepEqual(fx, [{ type: 'speak', text: '要做：发邮件给老王。单击确认，滑动取消' }]);
  assert.deepEqual(f.reduce({ type: 'tap' }), [{ type: 'sendConfirm', id: 'c1', approve: true }]);
  assert.equal(f.state.mode, 'thinking');
});

test('确认：下滑取消', () => {
  const f = createFlow();
  toConfirm(f);
  assert.deepEqual(f.reduce({ type: 'swipeDown' }), [{ type: 'sendConfirm', id: 'c1', approve: false }]);
});

test('确认：30 秒没反应自动取消', () => {
  const f = createFlow();
  toConfirm(f, 1000);
  assert.deepEqual(f.reduce({ type: 'tick', now: 30999 }), []);
  assert.deepEqual(f.reduce({ type: 'tick', now: 31001 }), [{ type: 'sendConfirm', id: 'c1', approve: false }]);
  assert.equal(f.state.mode, 'thinking');
});

test('确认中说唤醒词不打断', () => {
  const f = createFlow();
  toConfirm(f);
  assert.deepEqual(f.reduce({ type: 'wake' }), []);
  assert.equal(f.state.mode, 'confirming');
});

const NAV = { type: 'navigate', destination: { type: 'poi', provider: 'amap', id: 'B0' }, travel_mode: 'walking', name: '断桥' };

test('导航：单击开始', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '去断桥' });
  f.reduce({ type: 'event', event: { type: 'delta', text: '好的' } });
  const fx = f.reduce({ type: 'event', now: 0, event: NAV });
  assert.equal(f.state.mode, 'navigating-confirm');
  assert.deepEqual(fx, [{ type: 'speak', text: '导航去断桥？单击开始，滑动取消' }]);
  assert.deepEqual(f.reduce({ type: 'tap' }),
    [{ type: 'startNavigation', destination: NAV.destination, travel_mode: 'walking', name: '断桥' }]);
  assert.equal(f.state.mode, 'answering');
});

test('导航：超时取消，回到原状态', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '去断桥' });
  f.reduce({ type: 'event', now: 0, event: NAV });
  assert.deepEqual(f.reduce({ type: 'tick', now: 30001 }), []);
  assert.equal(f.state.mode, 'thinking');
  assert.equal(f.state.status, '已取消导航');
});

test('出错：显示并播报', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '你好' });
  const fx = f.reduce({ type: 'event', event: { type: 'error', message: '这次太久了，请再问一次' } });
  assert.equal(f.state.mode, 'error');
  assert.equal(f.state.error, '这次太久了，请再问一次');
  assert.deepEqual(fx, [{ type: 'speak', text: '这次太久了，请再问一次' }]);
});

test('网络错误：显示原因，单击重新开始听', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '你好' });
  f.reduce({ type: 'netError', message: '连不上 Mac mini' });
  assert.equal(f.state.mode, 'error');
  assert.equal(f.state.error, '连不上 Mac mini');
  assert.deepEqual(types(f.reduce({ type: 'tap' })), ['startListening']);
});

// ---------- 免按键：打开就听、答完接着听 ----------
test('打开应用就开始听，没说话就安静回待命', () => {
  const f = createFlow();
  assert.deepEqual(types(f.reduce({ type: 'open' })), ['startListening']);
  assert.equal(f.state.mode, 'listening');
  assert.deepEqual(f.reduce({ type: 'heard', text: '' }), []);
  assert.equal(f.state.mode, 'idle');
  assert.equal(f.state.status, '说「乐奇」或单击继续');
});

test('回答念完后自动接着听（追问不用按键）', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '附近咖啡' });
  const fx = f.reduce({ type: 'event', event: { type: 'done', text: '有两家。' } });
  assert.deepEqual(fx, [{ type: 'speak', text: '有两家。' }, { type: 'listenAfterSpeech' }]);
  assert.equal(f.state.mode, 'idle');
  assert.deepEqual(types(f.reduce({ type: 'spoken' })), ['startListening']);
  assert.equal(f.state.mode, 'listening');
  f.reduce({ type: 'heard', text: '' });
  assert.equal(f.state.status, '说「乐奇」或单击继续');
});

test('只在回答完之后才接着听：回答中途念完一段不算', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '附近咖啡' });
  f.reduce({ type: 'event', event: { type: 'delta', text: '我查一下。' } });
  assert.deepEqual(f.reduce({ type: 'spoken' }), []);
  assert.equal(f.state.mode, 'answering');
});

test('答完还在念时单击：停下并马上听，念完事件不会再开一次', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '讲个故事' });
  f.reduce({ type: 'event', event: { type: 'done', text: '从前有座山。' } });
  assert.deepEqual(types(f.reduce({ type: 'tap' })), ['startListening']); // 页面开始听时会先停掉播报
  assert.equal(f.state.mode, 'listening');
  assert.deepEqual(f.reduce({ type: 'spoken' }), []);
});

test('回答流式中途单击打断后，念完事件不会自己开始听', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '讲个故事' });
  f.reduce({ type: 'event', event: { type: 'delta', text: '从前有座山。' } });
  assert.deepEqual(types(f.reduce({ type: 'tap' })), ['stopSpeaking', 'abortAsk']);
  assert.deepEqual(f.reduce({ type: 'spoken' }), []);
  assert.equal(f.state.mode, 'idle');
});

test('出错后不自动接着听', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  f.reduce({ type: 'heard', text: '你好' });
  f.reduce({ type: 'netError', message: '连不上 Mac mini：timeout' });
  assert.deepEqual(f.reduce({ type: 'spoken' }), []);
  assert.equal(f.state.mode, 'error');
});

test('换个话题后也接着听', () => {
  const f = createFlow();
  f.reduce({ type: 'tap' });
  const fx = f.reduce({ type: 'heard', text: '换个话题' });
  assert.deepEqual(types(fx), ['newTopic', 'speak', 'listenAfterSpeech']);
  assert.deepEqual(types(f.reduce({ type: 'spoken' })), ['startListening']);
});

// ---------- 播报队列 ----------
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// 假合成：合成耗时 synthMs，音频时长 durMs；播放器按真实时间推进 currentTime，播完不会自己变 paused
function fakeTts(log, { synthMs = 30, durMs = 60 } = {}) {
  return {
    synthesize: async (text) => {
      log.push(`合成开始:${text}`);
      await wait(synthMs);
      return { text, finished: Promise.resolve({ duration: durMs / 1000 }), abort() { log.push(`取消合成:${text}`); } };
    },
    makePlayer: (task) => {
      let t0 = 0;
      return {
        paused: true,
        play() { t0 = Date.now(); this.paused = false; log.push(`播放:${task.text}`); },
        get currentTime() { return t0 ? (Date.now() - t0) / 1000 : 0; },
        stop() { log.push(`停:${task.text}`); },
        destroy() {},
      };
    },
  };
}

test('播报：按真实音频时长等，不按字数估（句间没有长停顿）', async () => {
  const log = [];
  let idle = 0;
  const q = createSpeechQueue({ ...fakeTts(log, { durMs: 60 }), onIdle: () => { idle += 1; } });
  const t0 = Date.now();
  q.enqueue('第一句很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长。');
  q.enqueue('第二句。');
  while (!idle) await wait(5);
  const ms = Date.now() - t0;
  assert.ok(ms < 400, `两句共用了 ${ms}ms，按字数估会超过 7 秒`);
  assert.deepEqual(log.filter((x) => x.startsWith('播放')), ['播放:第一句很长很长很长很长很长很长很长很长很长很长很长很长很长很长很长。', '播放:第二句。']);
});

test('播报：念当前句时就提前合成下一句', async () => {
  const log = [];
  let idle = 0;
  const q = createSpeechQueue({ ...fakeTts(log, { synthMs: 40, durMs: 100 }), onIdle: () => { idle += 1; } });
  q.enqueue('一。');
  q.enqueue('二。');
  while (!idle) await wait(5);
  assert.ok(log.indexOf('合成开始:二。') < log.indexOf('播放:二。'));
  assert.ok(log.indexOf('合成开始:二。') < log.indexOf('播放:一。') + 2, '第二句的合成应在第一句播放期间开始');
});

test('播报：stop 清空队列、不触发念完', async () => {
  const log = [];
  let idle = 0;
  const q = createSpeechQueue({ ...fakeTts(log, { durMs: 200 }), onIdle: () => { idle += 1; } });
  q.enqueue('一。');
  q.enqueue('二。');
  await wait(60);
  q.stop();
  await wait(300);
  assert.equal(idle, 0);
  assert.equal(log.includes('播放:二。'), false);
  assert.equal(q.busy, false);
});

test('播报：合成失败跳过这一句，继续下一句', async () => {
  const log = [];
  let idle = 0;
  const tts = fakeTts(log);
  const q = createSpeechQueue({
    synthesize: async (text) => { if (text === '坏。') throw new Error('x'); return tts.synthesize(text); },
    makePlayer: tts.makePlayer,
    onIdle: () => { idle += 1; },
  });
  q.enqueue('坏。');
  q.enqueue('好。');
  while (!idle) await wait(5);
  assert.deepEqual(log.filter((x) => x.startsWith('播放')), ['播放:好。']);
});

// ---------- 选中转站地址（局域网优先） ----------
test('局域网连得上就用局域网，不再试公网', async () => {
  const tried = [];
  const r = await pickRelay(
    [{ url: 'http://lan', label: '局域网', timeout: 1500 }, { url: 'https://pub', label: '公网', timeout: 8000 }],
    async (c) => { tried.push(c.url); return { status: 200 }; },
  );
  assert.equal(r.url, 'http://lan');
  assert.equal(r.label, '局域网');
  assert.deepEqual(tried, ['http://lan']);
});

test('局域网连不上就退到公网，并记下局域网的错', async () => {
  const r = await pickRelay(
    [{ url: 'http://lan', label: '局域网' }, { url: 'https://pub', label: '公网' }],
    async (c) => { if (c.url === 'http://lan') throw new Error('timeout'); return { status: 200 }; },
  );
  assert.equal(r.url, 'https://pub');
  assert.equal(r.res.status, 200);
  assert.deepEqual(r.errors, ['局域网：timeout']);
});

test('都连不上时 url 为空，错误逐个列出', async () => {
  const r = await pickRelay(
    [{ url: 'http://lan', label: '局域网' }, { url: 'https://pub', label: '公网' }],
    async () => { throw new Error('断网'); },
  );
  assert.equal(r.url, null);
  assert.deepEqual(r.errors, ['局域网：断网', '公网：断网']);
});

test('没配局域网地址时跳过空项', async () => {
  const r = await pickRelay([{ url: '', label: '局域网' }, { url: 'https://pub', label: '公网' }], async () => ({ status: 200 }));
  assert.equal(r.url, 'https://pub');
  assert.deepEqual(r.errors, []);
});

await Promise.all(pending);
console.log(`\n全部通过：${passed} 项`);
