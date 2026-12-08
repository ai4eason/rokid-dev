// 按顺序试几个中转站地址，第一个能连上的就用它（局域网优先，连不上再走公网）。
// candidates: [{ url, label, timeout }]，url 为空的跳过。
// probe(candidate) -> Promise<response>；抛错表示连不上。返回 { url, label, res, errors }。
export async function pickRelay(candidates, probe) {
  const errors = [];
  for (const c of candidates) {
    if (!c.url) continue;
    try {
      const res = await probe(c);
      return { url: c.url, label: c.label, res, errors };
    } catch (e) {
      errors.push(c.label + '：' + ((e && (e.message || e.name)) || String(e)));
    }
  }
  return { url: null, label: '', res: null, errors };
}
