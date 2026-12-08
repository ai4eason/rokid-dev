// 解析中转站 /v1/ask 返回的 SSE：每条 `data: <JSON>`，空行分隔。
export function createParser(onEvent) {
  let buffer = '';

  function flushBlock(block) {
    const data = block
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).replace(/^ /, ''))
      .join('\n');
    if (!data) return;
    let obj;
    try {
      obj = JSON.parse(data);
    } catch (e) {
      return;
    }
    onEvent(obj);
  }

  return {
    push(chunk) {
      buffer += String(chunk).replace(/\r\n/g, '\n');
      let at;
      while ((at = buffer.indexOf('\n\n')) >= 0) {
        flushBlock(buffer.slice(0, at));
        buffer = buffer.slice(at + 2);
      }
    },
    end() {
      if (buffer.trim()) flushBlock(buffer);
      buffer = '';
    },
  };
}
