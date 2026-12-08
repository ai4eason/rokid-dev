// 复制为 config.js 并填入（config.js 不进 git）。
export const RELAY_URL = 'https://glass.llamaindex.chat';
// 和 Mac mini 在同一局域网时直连（不绕 Cloudflare），连不上自动退回上面的公网地址；留空就只走公网
export const RELAY_LAN_URL = '';
export const RELAY_TOKEN = '在 Mac mini 的 ~/assistant/.env 里的 RELAY_TOKEN';
