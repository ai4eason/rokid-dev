// 播报用的文字处理：去 Markdown 符号、按句切分、过滤没意义的识别结果。

export function stripMarkdown(md) {
  return String(md)
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/(\*\*|__|`)/g, '')
    .replace(/^\s*#{1,6}\s+/gm, '')
    .replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, '');
}

const END = /[。！？；!?\n]|\.(?=\s|$)/;

export function splitSentences(buffer) {
  const sentences = [];
  let rest = String(buffer);
  let m;
  while ((m = END.exec(rest))) {
    const cut = m.index + 1;
    const piece = rest.slice(0, cut).replace(/\n$/, '').trim();
    if (piece) sentences.push(piece);
    rest = rest.slice(cut);
    if (m[0] === '.' && !rest) break;
  }
  return { sentences, rest };
}

export function shouldSend(text) {
  return String(text || '').replace(/[\s\p{P}\p{S}]/gu, '').length > 0;
}

export function isNewTopic(text) {
  return /新话题|换个话题/.test(String(text || ''));
}
