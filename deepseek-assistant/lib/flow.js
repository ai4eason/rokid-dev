// 眼镜端交互流程：纯状态机。reduce(action) 改状态并返回要做的事（effects），由页面去执行。
import { splitSentences, stripMarkdown, shouldSend, isNewTopic } from './speech-text.js';

export const CONFIRM_MS = 30000;

export function createFlow() {
  const flow = {
    state: {
      mode: 'idle', // idle | listening | thinking | answering | confirming | navigating-confirm | error
      question: '',
      answer: '',
      status: '',
      error: '',
      confirm: null, // { id, summary }
      nav: null, // { destination, travel_mode, name }
      deadline: 0,
      back: 'thinking',
      pending: '', // 还没念的半句
      streamed: '', // 流式收到的文字（已去 Markdown）
      followUp: false, // 回答念完后要不要接着听
      quiet: false, // 这次是自动开始听的：没说话就安静回待命
    },
    reduce(action) {
      return reduce(flow.state, action);
    },
  };
  return flow;
}

function speakSentences(s, text, flush = false) {
  const { sentences, rest } = splitSentences(s.pending + text);
  s.pending = rest;
  if (flush && rest.trim()) sentences.push(rest.trim());
  if (flush) s.pending = '';
  return sentences.map((t) => ({ type: 'speak', text: t }));
}

// 已念过的文字末尾和完整回答开头重合多少个字
function overlap(spoken, full) {
  for (let k = Math.min(spoken.length, full.length); k > 0; k -= 1) {
    if (spoken.endsWith(full.slice(0, k))) return k;
  }
  return 0;
}

const QUIET_HINT = '说「乐奇」或单击继续';

function startListening(s, quiet = false) {
  s.mode = 'listening';
  s.status = '';
  s.error = '';
  s.followUp = false;
  s.quiet = quiet;
  return [{ type: 'startListening' }];
}

function interrupt(s) {
  s.mode = 'idle';
  s.pending = '';
  s.followUp = false;
  return [{ type: 'stopSpeaking' }, { type: 'abortAsk' }];
}

// 回答完：等页面把话念完（spoken）再接着听
function listenAfter(s) {
  s.followUp = true;
  return [{ type: 'listenAfterSpeech' }];
}

function reduce(s, a) {
  const busy = s.mode === 'thinking' || s.mode === 'answering';
  const confirming = s.mode === 'confirming' || s.mode === 'navigating-confirm';

  switch (a.type) {
    case 'open':
      return s.mode === 'idle' ? startListening(s, true) : [];

    case 'spoken':
      if (!s.followUp || s.mode !== 'idle') return [];
      return startListening(s, true);

    case 'wake':
      if (confirming || s.mode === 'listening') return [];
      if (busy) return [...interrupt(s), ...startListening(s)];
      return startListening(s);

    case 'tap':
      if (s.mode === 'confirming') return decideConfirm(s, true);
      if (s.mode === 'navigating-confirm') return decideNav(s, true);
      if (busy) return interrupt(s);
      if (s.mode === 'listening') return [];
      return startListening(s);

    case 'swipeDown':
      if (s.mode === 'confirming') return decideConfirm(s, false);
      if (s.mode === 'navigating-confirm') return decideNav(s, false);
      return [];

    case 'tick':
      if (confirming && a.now > s.deadline) {
        return s.mode === 'confirming' ? decideConfirm(s, false) : decideNav(s, false);
      }
      return [];

    case 'heard': {
      const text = String(a.text || '').trim();
      if (!shouldSend(text)) {
        s.mode = 'idle';
        s.status = s.quiet ? QUIET_HINT : '没听清，再说一次';
        return [];
      }
      if (isNewTopic(text)) {
        s.mode = 'idle';
        s.question = '';
        s.answer = '';
        s.status = '已开始新话题';
        return [{ type: 'newTopic' }, { type: 'speak', text: '好的，换个话题。' }, ...listenAfter(s)];
      }
      s.mode = 'thinking';
      s.question = text;
      s.answer = '';
      s.status = '';
      s.pending = '';
      s.streamed = '';
      return [{ type: 'ask', text }];
    }

    case 'event':
      return onEvent(s, a.event || {}, a.now || 0);

    case 'netError':
      s.mode = 'error';
      s.error = a.message;
      s.pending = '';
      s.followUp = false;
      return [{ type: 'speak', text: a.message }];

    default:
      return [];
  }
}

function onEvent(s, ev, now) {
  switch (ev.type) {
    case 'status':
      s.status = ev.text;
      return [];
    case 'delta':
      if (!s.answer) s.mode = s.mode === 'thinking' ? 'answering' : s.mode;
      s.answer += ev.text;
      s.streamed += stripMarkdown(ev.text);
      return speakSentences(s, stripMarkdown(ev.text));
    case 'done': {
      // 完整回答里没念过的部分才念；流式里还没念的半句以完整回答为准
      const full = stripMarkdown(ev.text);
      const spoken = s.streamed.slice(0, s.streamed.length - s.pending.length);
      s.pending = '';
      const fx = speakSentences(s, full.slice(overlap(spoken, full)), true);
      s.streamed = '';
      s.answer = ev.text;
      s.status = '';
      s.mode = 'idle';
      return [...fx, ...listenAfter(s)];
    }
    case 'error':
      s.mode = 'error';
      s.error = ev.message;
      s.pending = '';
      s.followUp = false;
      return [{ type: 'speak', text: ev.message }];
    case 'confirm':
      s.back = s.answer ? 'answering' : 'thinking';
      s.mode = 'confirming';
      s.confirm = { id: ev.id, summary: ev.summary };
      s.deadline = now + CONFIRM_MS;
      return [{ type: 'speak', text: `要做：${ev.summary}。单击确认，滑动取消` }];
    case 'navigate':
      s.back = s.answer ? 'answering' : 'thinking';
      s.mode = 'navigating-confirm';
      s.nav = { destination: ev.destination, travel_mode: ev.travel_mode, name: ev.name };
      s.deadline = now + CONFIRM_MS;
      return [{ type: 'speak', text: `导航去${ev.name}？单击开始，滑动取消` }];
    default:
      return [];
  }
}

function decideConfirm(s, approve) {
  const id = s.confirm.id;
  s.confirm = null;
  s.mode = s.back;
  return [{ type: 'sendConfirm', id, approve }];
}

function decideNav(s, go) {
  const nav = s.nav;
  s.nav = null;
  s.mode = s.back;
  if (!go) {
    s.status = '已取消导航';
    return [];
  }
  return [{ type: 'startNavigation', ...nav }];
}
