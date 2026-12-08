<script def>
{
  "navigationBarTitleText": "DeepSeek 助手"
}
</script>

<script setup>
// DeepSeek 助手：说话 → 系统识别 → Mac mini 上的 Harness → 镜片显示 + 系统声音播报。
// 交互逻辑都在 lib/flow.js（node 测试覆盖），这里只负责把 effects 落到运行时 API。
import { RELAY_URL, RELAY_LAN_URL, RELAY_TOKEN } from '../../lib/config.js';
import { createFlow } from '../../lib/flow.js';
import { createParser } from '../../lib/sse.js';
import { createSpeechQueue } from '../../lib/speech-queue.js';
import { pickRelay } from '../../lib/relay-pick.js';

const LAN_PROBE_MS = 1500;

const ASK_TIMEOUT_MS = 130000;
const SWIPE_CODES = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];
const MODE_HINT = {
  idle: '说「乐奇」或单击提问',
  listening: '在听…',
  thinking: '在想…',
  answering: '单击打断',
  confirming: '单击确认 · 滑动取消',
  'navigating-confirm': '单击开始导航 · 滑动取消',
  error: '单击重新提问',
};

function describe(e) {
  if (!e) return '未知错误';
  return e.message || e.name || String(e);
}

function authHeaders(extra) {
  return Object.assign({ Authorization: 'Bearer ' + RELAY_TOKEN }, extra || {});
}

export default {
  data: {
    connection: '连接中…',
    mode: 'idle',
    hint: MODE_HINT.idle,
    question: '',
    answer: '',
    status: '',
    error: '',
    confirmText: '',
    streaming: false,
    debug: false,
    debugText: '',
  },

  onLoad() {
    this.flow = createFlow();
    this.speech = createSpeechQueue({
      synthesize: (text) => speechSynthesis.synthesize(new SpeechSynthesisUtterance(text)),
      makePlayer: (task) => new SpeechAudioPlayer(task),
      onIdle: () => this.dispatch({ type: 'spoken' }), // 全部念完
    });
    this.debug = typeof SpeechRecognition === 'undefined';
    this.setData({ debug: this.debug });
    this.checkHealth();
  },

  // 第一帧出来后就开始听（像自带助手一样不用先按键）
  onReady() {
    this.dispatch({ type: 'open' });
  },

  onUnload() {
    this.unloaded = true;
    this.stopListening();
    this.stopSpeaking();
    this.abortAsk();
    this.stopTicker();
  },

  // ---------- 输入 ----------
  onKeyUp(event) {
    const code = event && event.code;
    let handled = false;
    if (code === 'Enter') {
      this.dispatch({ type: 'tap' });
      handled = true;
    } else if (SWIPE_CODES.includes(code)) {
      const mode = this.flow.state.mode;
      if (mode === 'confirming' || mode === 'navigating-confirm') {
        this.dispatch({ type: 'swipeDown' });
        handled = true;
      }
      // 其他状态保留系统默认的上下滚动
    }
    if (handled && event.preventDefault) event.preventDefault();
  },

  onVoiceWakeup(event) {
    if (event && event.preventDefault) event.preventDefault();
    this.dispatch({ type: 'wake' });
  },

  onDebugInput(event) {
    this.setData({ debugText: event.detail.value });
  },

  onDebugSend() {
    this.dispatch({ type: 'tap' });
  },

  // ---------- 状态机 ----------
  dispatch(action) {
    if (this.unloaded) return;
    const effects = this.flow.reduce(action);
    for (const effect of effects) this.run(effect);
    this.render();
  },

  render() {
    const s = this.flow.state;
    let confirmText = '';
    if (s.mode === 'confirming' && s.confirm) confirmText = '要做：' + s.confirm.summary;
    if (s.mode === 'navigating-confirm' && s.nav) confirmText = '导航去 ' + s.nav.name;
    const confirming = s.mode === 'confirming' || s.mode === 'navigating-confirm';
    if (confirming) this.startTicker();
    else this.stopTicker();
    this.setData({
      mode: s.mode,
      hint: MODE_HINT[s.mode] || '',
      question: s.question,
      answer: s.answer,
      status: s.status,
      error: s.error,
      confirmText,
      streaming: s.mode === 'answering',
    });
  },

  run(effect) {
    switch (effect.type) {
      case 'startListening': return this.startListening();
      case 'ask': return this.ask(effect.text);
      case 'abortAsk': return this.abortAsk();
      case 'speak': return this.enqueueSpeech(effect.text);
      case 'stopSpeaking': return this.stopSpeaking();
      case 'newTopic': return this.post('/v1/new-topic', {});
      case 'sendConfirm': return this.post('/v1/confirm', { id: effect.id, approve: effect.approve });
      case 'startNavigation': return this.startNavigation(effect);
      case 'listenAfterSpeech':
        if (!this.speech.busy) setTimeout(() => this.dispatch({ type: 'spoken' }), 0);
        return undefined;
      default: return undefined;
    }
  },

  startTicker() {
    if (this.ticker) return;
    this.ticker = setInterval(() => this.dispatch({ type: 'tick', now: Date.now() }), 1000);
  },

  stopTicker() {
    if (this.ticker) clearInterval(this.ticker);
    this.ticker = null;
  },

  // ---------- 连接 ----------
  async checkHealth() {
    const picked = await pickRelay(
      [
        { url: RELAY_LAN_URL, label: '局域网', timeout: LAN_PROBE_MS },
        { url: RELAY_URL, label: '公网', timeout: 8000 },
      ],
      async (c) => {
        const res = await fetch(c.url + '/v1/health', { headers: authHeaders(), timeout: c.timeout });
        // 401 说明连到了，只是口令不对；其它非 200（如 404）当作这条路不通，换下一条
        if (!res.ok && res.status !== 401) throw new Error('HTTP ' + res.status);
        return res;
      },
    );
    if (!picked.url) return this.setConnection('连不上 Mac mini：' + picked.errors.join('；'));
    this.relayUrl = picked.url;
    const res = picked.res;
    if (res.status === 401) return this.setConnection('口令不对');
    if (!res.ok) return this.setConnection('连不上 Mac mini（' + picked.label + ' HTTP ' + res.status + '）');
    this.setConnection('● 已连接（' + picked.label + '）');
  },

  relay() {
    return this.relayUrl || RELAY_URL;
  },

  setConnection(text) {
    if (!this.unloaded) this.setData({ connection: text });
  },

  async post(path, body) {
    try {
      await fetch(this.relay() + path, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
        timeout: 8000,
      });
    } catch (e) {
      // 确认没送到时，中转站会在超时后按拒绝处理
    }
  },

  // ---------- 识别 ----------
  startListening() {
    this.stopSpeaking();
    this.locationPromise = this.getLocation(); // 你说话的同时取位置，提问时不用再等
    if (this.debug) {
      const text = this.data.debugText;
      this.setData({ debugText: '' });
      setTimeout(() => this.dispatch({ type: 'heard', text }), 0);
      return;
    }
    try {
      const rec = new SpeechRecognition();
      rec.lang = 'zh-CN';
      rec.interimResults = true;
      let finalText = '';
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        this.recognition = null;
        this.dispatch({ type: 'heard', text: finalText });
      };
      rec.onresult = (event) => {
        let interim = '';
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const result = event.results[i];
          if (result.isFinal) finalText += result[0].transcript;
          else interim += result[0].transcript;
        }
        if (!this.unloaded) this.setData({ question: finalText + interim });
      };
      rec.onerror = (event) => {
        // 电脑预览里没有真语音：识别直接报错时，显示打字输入框代替
        const code = event && event.error;
        if (code && code !== 'no-speech' && code !== 'aborted' && !this.debug) {
          this.debug = true;
          if (!this.unloaded) this.setData({ debug: true });
        }
        finish();
      };
      rec.onend = finish;
      this.recognition = rec;
      rec.start();
    } catch (e) {
      this.recognition = null;
      setTimeout(() => this.dispatch({ type: 'netError', message: '没法开始听：' + ((e && e.message) || e) }), 0);
    }
  },

  stopListening() {
    if (this.recognition) {
      try { this.recognition.abort(); } catch (e) { /* 已结束 */ }
      this.recognition = null;
    }
  },

  // ---------- 提问 ----------
  getLocation() {
    return new Promise((resolve) => {
      try {
        navigator.geolocation.getCurrentPosition(
          (pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy }),
          () => resolve(null),
          { timeout: 3000, maximumAge: 120000 },
        );
      } catch (e) {
        resolve(null);
      }
    });
  },

  async ask(text) {
    this.abortAsk();
    const controller = new AbortController();
    this.askController = controller;
    const location = await (this.locationPromise || this.getLocation());
    this.locationPromise = null;
    if (controller.signal.aborted) return;
    const body = location ? { text, location } : { text };
    try {
      const res = await fetch(this.relay() + '/v1/ask', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
        signal: controller.signal,
        timeout: ASK_TIMEOUT_MS,
      });
      if (!res.ok) {
        let detail = 'HTTP ' + res.status;
        try { detail = (await res.json()).detail || detail; } catch (e) { /* 不是 JSON */ }
        if (res.status === 401) detail = '口令不对';
        this.dispatch({ type: 'netError', message: detail });
        return;
      }
      const parser = createParser((event) => this.dispatch({ type: 'event', event, now: Date.now() }));
      const stream = res.body.pipeThrough(new TextDecoderStream('utf-8'));
      for await (const chunk of stream) {
        if (controller.signal.aborted) break;
        parser.push(chunk);
      }
      parser.end();
    } catch (e) {
      if (!controller.signal.aborted) {
        this.dispatch({ type: 'netError', message: '连不上 Mac mini：' + describe(e) });
        this.checkHealth(); // 可能离开了局域网，重新选地址
      }
    } finally {
      if (this.askController === controller) this.askController = null;
    }
  },

  abortAsk() {
    if (this.askController) {
      this.askController.abort();
      this.askController = null;
    }
  },

  // ---------- 播报（逐句排队，单击可停） ----------
  enqueueSpeech(text) {
    if (!this.unloaded) this.speech.enqueue(text);
  },

  stopSpeaking() {
    if (this.speech) this.speech.stop();
  },

  // ---------- 导航 ----------
  async startNavigation(nav) {
    try {
      const caps = await navigator.maps.getCapabilities();
      if (!caps.supported || !caps.travelModes.length) {
        this.enqueueSpeech('这副眼镜不支持导航。');
        return;
      }
      const mode = caps.travelModes.includes(nav.travel_mode) ? nav.travel_mode : caps.travelModes[0];
      this.stopSpeaking();
      await navigator.maps.navigate({ destination: nav.destination, travelMode: mode });
    } catch (e) {
      this.enqueueSpeech('导航没能开始：' + ((e && (e.reason || e.message)) || e));
    }
  },
};
</script>

<page>
  <view class="container">
    <view class="top">
      <text class="title">DeepSeek 助手</text>
      <text class="conn">{{ connection }}</text>
    </view>

    <text ink:if="{{ question }}" class="question">你：{{ question }}</text>

    <view ink:if="{{ confirmText }}" class="confirm">
      <text class="confirm-text">{{ confirmText }}</text>
    </view>

    <text ink:if="{{ error }}" class="error">{{ error }}</text>

    <scroll-view ink:if="{{ answer }}" class="answer" scroll-y="true">
      <streamdown content="{{ answer }}" streaming="{{ streaming }}" color="rgba(64,255,94,0.72)" font-size="15"></streamdown>
    </scroll-view>

    <text ink:if="{{ status }}" class="status">▸ {{ status }}</text>

    <view ink:if="{{ debug }}" class="debug">
      <input value="{{ debugText }}" placeholder="预览里没有语音，在这里打字" bindinput="onDebugInput" />
      <button bindtap="onDebugSend">发送</button>
    </view>

    <text class="hint">{{ hint }}</text>
  </view>
</page>

<style>
/* 官方单色绿屏规范：画布 480x352，安全边距 16/12px；黑色 = 透明 */
.container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  padding: 12px 16px;
}
.top {
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.title {
  color: rgba(64, 255, 94, 0.48);
  font-size: 13px;
}
.conn {
  color: rgba(64, 255, 94, 0.48);
  font-size: 12px;
}
.question {
  color: rgba(64, 255, 94, 0.48);
  font-size: 14px;
  margin-bottom: 6px;
}
.answer {
  flex: 1;
}
.status {
  color: rgba(64, 255, 94, 0.48);
  font-size: 13px;
  margin-top: 4px;
}
.confirm {
  border: 1px solid rgba(64, 255, 94, 0.72);
  padding: 8px 10px;
  margin: 6px 0;
}
.confirm-text {
  color: #40ff5e;
  font-size: 17px;
  font-weight: 500;
}
.error {
  color: #40ff5e;
  font-size: 16px;
  margin: 6px 0;
}
.debug {
  display: flex;
  flex-direction: row;
  margin-top: 6px;
}
.hint {
  color: rgba(64, 255, 94, 0.48);
  font-size: 12px;
  margin-top: auto;
  padding-top: 6px;
  text-align: center;
}
</style>
