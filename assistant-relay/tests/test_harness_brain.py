import asyncio
import json
from pathlib import Path

import pytest

from relay import events
from relay.brain import AskContext
from relay.harness_brain import HarnessBrain, tool_label

from .fake_harness import FakeHarness
from .test_app import make_settings

FIXTURE = str(Path(__file__).parent / "fixtures" / "amap_turn.jsonl")


def make_brain(tmp_path, fake, **kw):
    s = make_settings(tmp_path, **kw)
    return HarnessBrain(s, factory=lambda settings, patch: fake), s


async def ask(brain, text="附近有咖啡吗"):
    sent = []
    reply = await brain.ask(text, AskContext(location=None, emit=sent.append))
    return reply, sent


async def test_notifications_to_events(tmp_path):
    brain, _ = make_brain(tmp_path, FakeHarness(FIXTURE))
    reply, sent = await ask(brain)
    assert reply == "附近有两家。"
    assert sent == [
        events.delta("我查一下。"),
        events.status("正在用眼镜…"),
        events.status("正在用高德地图…"),
        events.delta("\n附近有两家。"),
    ]


def test_tool_labels():
    assert tool_label("mcp__amap__maps_text_search") == "高德地图"
    assert tool_label("mcp__memory__search_nodes") == "记忆"
    assert tool_label("mcp__glasses__start_navigation") == "眼镜"
    assert tool_label("bash") == "bash"


async def test_error_finish_raises(tmp_path):
    brain, _ = make_brain(tmp_path, FakeHarness(reply="", finish_reason="error"))
    with pytest.raises(RuntimeError):
        await ask(brain)


async def test_session_id_persisted_and_new_topic(tmp_path):
    fake = FakeHarness()
    brain, s = make_brain(tmp_path, fake)
    await ask(brain)
    first = json.loads((s.state_dir / "session.json").read_text())["id"]
    assert fake.runs[0][0] == first
    assert fake.runs[0][2] == "Asia/Shanghai"
    await brain.new_topic()
    await ask(brain)
    second = json.loads((s.state_dir / "session.json").read_text())["id"]
    assert second != first
    assert fake.runs[1][0] == second


async def test_restart_resumes_saved_session(tmp_path):
    fake1 = FakeHarness()
    brain1, s = make_brain(tmp_path, fake1)
    await ask(brain1)
    sid = fake1.runs[0][0]
    fake2 = FakeHarness()
    brain2 = HarnessBrain(s, factory=lambda settings, patch: fake2)
    await ask(brain2, "还记得吗")
    assert fake2.resumed == [sid]
    assert fake2.resume_options == [{"permission_mode": "read-only"}]  # 续上的会话也换成当前权限
    assert fake2.runs[0][0] == sid
    assert fake2.runs[0][1] == "还记得吗"  # 续上的会话不再加人设


async def test_resume_failure_starts_new_session(tmp_path):
    fake1 = FakeHarness()
    brain1, s = make_brain(tmp_path, fake1)
    await ask(brain1)
    fake2 = FakeHarness(resume_fails=True)
    brain2 = HarnessBrain(s, factory=lambda settings, patch: fake2)
    await ask(brain2)
    assert fake2.runs[0][0] != fake1.runs[0][0]


async def test_prompt_prefix_only_first_turn(tmp_path):
    fake = FakeHarness()
    brain, _ = make_brain(tmp_path, fake)
    await ask(brain, "第一句")
    await ask(brain, "第二句")
    assert fake.runs[0][1].endswith("第一句") and "简体中文" in fake.runs[0][1]
    assert fake.runs[1][1] == "第二句"


async def _approval_round(tmp_path, approve):
    fake = FakeHarness()
    brain, _ = make_brain(tmp_path, fake, confirm_timeout_s=0.3)
    sent = []
    fake.before_finish = lambda: (fake.push_approval("r1"), fake.client.responded.wait(2))
    task = asyncio.create_task(brain.ask("写文件", AskContext(location=None, emit=sent.append)))
    for _ in range(200):
        if sent:
            break
        await asyncio.sleep(0.01)
    assert sent[0]["type"] == "confirm"
    assert sent[0]["summary"] == "bash：要写 /tmp/x"
    if approve is not None:
        assert brain.resolve_confirm(sent[0]["id"], approve)
    await asyncio.wait_for(task, 3)
    return fake.client.responses["r1"]


async def test_approval_approved(tmp_path):
    assert await _approval_round(tmp_path, True) == {"outcome": "allowed-once"}


async def test_approval_rejected(tmp_path):
    assert await _approval_round(tmp_path, False) == {"outcome": "rejected"}


async def test_approval_timeout_rejects(tmp_path):
    assert await _approval_round(tmp_path, None) == {"outcome": "rejected"}


async def test_unknown_request_gets_error(tmp_path):
    fake = FakeHarness()
    brain, _ = make_brain(tmp_path, fake)
    await ask(brain)
    from deepseek_harness import IncomingRequest
    fake.client.requests.put(IncomingRequest(id="q9", method="weird/thing", payload={}))
    assert await asyncio.to_thread(fake.client.responded.wait, 2)
    assert fake.client.errors["q9"][0] == -32601


async def test_resolve_unknown_confirm(tmp_path):
    brain, _ = make_brain(tmp_path, FakeHarness())
    assert brain.resolve_confirm("nope", True) is False


async def test_overlapping_ask_rejected_while_previous_still_running(tmp_path):
    fake = FakeHarness()
    gate = asyncio.Event()
    import threading
    release = threading.Event()
    fake.before_finish = lambda: release.wait(2)
    brain, _ = make_brain(tmp_path, fake)
    first = asyncio.create_task(ask(brain, "一"))
    await asyncio.sleep(0.05)
    first.cancel()  # 中转站取消了，但 Harness 线程还在跑
    with pytest.raises(RuntimeError, match="还在收尾"):
        await ask(brain, "二")
    release.set()
    await asyncio.sleep(0.1)
    reply, _ = await ask(brain, "三")
    assert reply == "附近有两家。"


REAL = Path(__file__).parent / "fixtures" / "real_amap.jsonl"


def _real_fixture(tmp_path) -> tuple[str, str]:
    """真实录音（Mac mini，2026-12-08）：会话名换成 S，最终回答取最后一条消息的文字。"""
    text = REAL.read_text().replace('"record-1"', '"S"')
    path = tmp_path / "real.jsonl"
    path.write_text(text)
    final = ""
    for line in text.splitlines():
        event = json.loads(line)["payload"].get("event") or {}
        if event.get("type") == "assistant/message":
            final = "".join(b["text"] for b in event["data"]["message"]["content"] if b.get("type") == "text")
    return str(path), final


async def test_real_recording_streams_each_step_text(tmp_path):
    path, final = _real_fixture(tmp_path)
    brain, _ = make_brain(tmp_path, FakeHarness(path, reply=final))
    reply, sent = await ask(brain)
    assert reply == final
    assert sent == [
        events.delta("我查一下。"),
        events.status("正在用高德地图…"),  # 连着 12 次高德调用只提示一次
        events.delta("\n" + final),          # 第二段起前面加换行，眼镜按句切
    ]


def test_builtin_tool_labels():
    assert tool_label("list_mcp_resources") == "工具"
    assert tool_label("read_mcp_resource") == "工具"
    assert tool_label("mcp__weather__now") == "weather"


def test_default_factory_uses_read_only_permission(tmp_path):
    from relay.harness_brain import default_factory
    s = make_settings(tmp_path)
    assert s.permission_mode == "read-only"
    h = default_factory(s, tmp_path / "p.yml")
    assert h.config.env["DSH_PERMISSION_MODE"] == "read-only"
