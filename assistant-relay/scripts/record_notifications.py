"""在 Mac mini 上录 Harness 的真实通知，存成 tests/fixtures/real_*.jsonl，用来核对事件映射。

用法（在 ~/assistant 下，读 .env）：
  uv run --project relay python relay/scripts/record_notifications.py "问题" 输出文件
用独立的临时 DSH_HOME / 工作目录，不碰正在服务的会话。
"""
import json
import sys
import tempfile
from pathlib import Path

from relay.config import Settings
from relay.harness_brain import default_factory
from relay.harness_config import write_patch

question, out = sys.argv[1], Path(sys.argv[2])
base = Path(tempfile.mkdtemp(prefix="dsh-record-"))
s = Settings().model_copy(update={"dsh_home": base / "home", "workspace": base / "ws", "state_dir": base / "state"})
for p in (s.dsh_home, s.workspace, s.state_dir):
    p.mkdir(parents=True)
harness = default_factory(s, write_patch(s, s.state_dir / "p.yml"))
lines = []
with harness:
    result = harness.run(question, session_id="record-1",
                         on_notification=lambda n: lines.append(json.dumps({"method": n.method, "payload": n.payload}, ensure_ascii=False)))
out.write_text("\n".join(lines) + "\n")
print("final:", result.final_response)
print("notifications:", len(lines))
