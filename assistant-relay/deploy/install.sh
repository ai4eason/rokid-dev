#!/bin/zsh
# 在 Mac mini 上运行（幂等）：补全 ~/assistant/.env、装依赖、装 launchd 常驻任务。
# 不会打印任何密钥。DEEPSEEK_API_KEY 由用户自己写入；AMAP_KEY 可从标准输入传入（AMAP_FROM_STDIN=1）。
set -euo pipefail
A=~/assistant
ENV=$A/.env
umask 077
mkdir -p $A/state $A/dsh-home $A/workspace $A/tunnel ~/Library/Logs/assistant-relay
touch $ENV

set_kv() {  # set_kv KEY VALUE —— 只在 KEY 不存在时写入
  grep -q "^$1=" $ENV || print -r -- "$1=$2" >> $ENV
}
replace_kv() {
  { grep -v "^$1=" $ENV || true; } > $ENV.tmp
  print -r -- "$1=$2" >> $ENV.tmp
  mv $ENV.tmp $ENV
}

set_kv RELAY_TOKEN "$(openssl rand -hex 32)"
set_kv STATE_DIR $A/state
set_kv DSH_HOME $A/dsh-home
set_kv WORKSPACE $A/workspace
set_kv NODE_BIN $A/node/bin
set_kv DAILY_LIMIT 300
if [[ "${AMAP_FROM_STDIN:-0}" == 1 ]]; then
  read -r amap
  [[ -n "$amap" ]] && replace_kv AMAP_KEY "$amap"
fi
grep -q "^DEEPSEEK_API_KEY=." $ENV && echo "DeepSeek Key：已就绪" || echo "DeepSeek Key：还没写入"

cd $A/relay && ~/.local/bin/uv sync --frozen --no-dev -q

for name in assistant-relay assistant-tunnel; do
  [[ $name == assistant-tunnel && ! -f $A/tunnel/config.yml ]] && { echo "隧道配置还没有，跳过 $name"; continue; }
  plist=~/Library/LaunchAgents/com.opcx.$name.plist
  sed "s#__HOME__#$HOME#g" $A/relay/deploy/com.opcx.$name.plist > $plist
  launchctl bootout gui/$(id -u)/com.opcx.$name 2>/dev/null || true
  launchctl bootstrap gui/$(id -u) $plist
  echo "已启动 com.opcx.$name"
done
