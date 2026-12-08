import asyncio
import json

import httpx
import pytest

from relay import events
from relay.app import create_app
from relay.brain import ActiveRequest, Location
from relay.config import Settings

from .fake_brain import FakeBrain

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make_settings(tmp_path, **kw):
    return Settings(
        _env_file=None,
        relay_token=TOKEN,
        state_dir=tmp_path / "state",
        dsh_home=tmp_path / "dsh",
        workspace=tmp_path / "ws",
        **kw,
    )


def client_for(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay")


def parse_sse(body: str) -> list[dict]:
    out = []
    for block in body.split("\n\n"):
        block = block.strip()
        if block.startswith("data: "):
            out.append(json.loads(block[len("data: "):]))
    return out


async def test_health_requires_token(tmp_path):
    app = create_app(make_settings(tmp_path), FakeBrain())
    async with client_for(app) as c:
        assert (await c.get("/v1/health")).status_code == 401
        assert (await c.get("/v1/health", headers={"Authorization": "Bearer nope"})).status_code == 401
        r = await c.get("/v1/health", headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "harnessVersion": "fake-1"}


async def test_ask_streams_events(tmp_path):
    brain = FakeBrain(script=[events.status("想一下"), events.delta("你好")], reply="你好")
    app = create_app(make_settings(tmp_path), brain)
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": "嗨"}, headers=AUTH)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert parse_sse(r.text) == [
        {"type": "status", "text": "想一下"},
        {"type": "delta", "text": "你好"},
        {"type": "done", "text": "你好"},
    ]


async def test_ask_requires_token(tmp_path):
    app = create_app(make_settings(tmp_path), FakeBrain())
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": "嗨"})
    assert r.status_code == 401


async def test_ask_rejects_when_busy(tmp_path):
    brain = FakeBrain(hang=True)
    app = create_app(make_settings(tmp_path), brain)
    async with client_for(app) as c:
        first = asyncio.create_task(c.post("/v1/ask", json={"text": "一"}, headers=AUTH))
        await asyncio.wait_for(brain.started.wait(), 2)
        r = await c.post("/v1/ask", json={"text": "二"}, headers=AUTH)
        first.cancel()
    assert r.status_code == 409
    assert r.json()["detail"] == "上一个问题还在处理"


async def test_ask_timeout(tmp_path):
    brain = FakeBrain(hang=True)
    app = create_app(make_settings(tmp_path, ask_timeout_s=0.1), brain)
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": "一"}, headers=AUTH)
        assert parse_sse(r.text)[-1] == {"type": "error", "message": "这次太久了，请再问一次"}
        brain.hang = False
        r2 = await c.post("/v1/ask", json={"text": "二"}, headers=AUTH)
    assert r2.status_code == 200
    assert parse_sse(r2.text)[-1]["type"] == "done"


async def test_brain_exception_becomes_error_event(tmp_path):
    app = create_app(make_settings(tmp_path), FakeBrain(raise_exc=RuntimeError("坏了")))
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": "一"}, headers=AUTH)
    assert r.status_code == 200
    assert parse_sse(r.text)[-1] == {"type": "error", "message": "出错了：坏了"}


async def test_daily_limit(tmp_path):
    app = create_app(make_settings(tmp_path, daily_limit=1), FakeBrain())
    async with client_for(app) as c:
        assert (await c.post("/v1/ask", json={"text": "一"}, headers=AUTH)).status_code == 200
        r = await c.post("/v1/ask", json={"text": "二"}, headers=AUTH)
    assert r.status_code == 429
    assert r.json()["detail"] == "今天额度用完了"


async def test_daily_limit_survives_restart(tmp_path):
    s = make_settings(tmp_path, daily_limit=1)
    async with client_for(create_app(s, FakeBrain())) as c:
        await c.post("/v1/ask", json={"text": "一"}, headers=AUTH)
    async with client_for(create_app(s, FakeBrain())) as c:
        r = await c.post("/v1/ask", json={"text": "二"}, headers=AUTH)
    assert r.status_code == 429


async def test_confirm_roundtrip(tmp_path):
    brain = FakeBrain(confirm=("c1", "发邮件给老王"), reply="发好了")
    app = create_app(make_settings(tmp_path), brain)
    async with client_for(app) as c:
        ask = asyncio.create_task(c.post("/v1/ask", json={"text": "发邮件"}, headers=AUTH))
        for _ in range(200):
            if "c1" in brain._pending:
                break
            await asyncio.sleep(0.01)
        assert (await c.post("/v1/confirm", json={"id": "nope", "approve": True}, headers=AUTH)).status_code == 404
        r = await c.post("/v1/confirm", json={"id": "c1", "approve": True}, headers=AUTH)
        assert r.status_code == 200
        body = (await ask).text
    assert brain.confirm_result is True
    assert parse_sse(body) == [
        {"type": "confirm", "id": "c1", "summary": "发邮件给老王"},
        {"type": "done", "text": "发好了"},
    ]


async def test_new_topic(tmp_path):
    brain = FakeBrain()
    app = create_app(make_settings(tmp_path), brain)
    async with client_for(app) as c:
        r = await c.post("/v1/new-topic", headers=AUTH)
    assert r.status_code == 200
    assert brain.new_topic_calls == 1


async def test_ask_passes_location(tmp_path):
    seen = {}

    class LocBrain(FakeBrain):
        async def ask(self, text, ctx):
            seen["active"] = ActiveRequest.current
            return await super().ask(text, ctx)

    brain = LocBrain()
    app = create_app(make_settings(tmp_path), brain)
    async with client_for(app) as c:
        await c.post("/v1/ask", json={"text": "附近", "location": {"lat": 30.1, "lon": 120.2, "accuracy": 15}}, headers=AUTH)
        await c.post("/v1/ask", json={"text": "你好"}, headers=AUTH)
    assert brain.contexts[0].location == Location(lat=30.1, lon=120.2, accuracy=15)
    assert brain.contexts[1].location is None
    assert seen["active"] is brain.contexts[1]
    assert ActiveRequest.current is None


@pytest.mark.parametrize("text", ["", "   ", "\n"])
async def test_empty_text_rejected(tmp_path, text):
    app = create_app(make_settings(tmp_path), FakeBrain())
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": text}, headers=AUTH)
    assert r.status_code == 422


async def test_client_disconnect_cancels_brain(tmp_path):
    brain = FakeBrain(hang=True)
    app = create_app(make_settings(tmp_path), brain)
    body = json.dumps({"text": "一"}).encode()
    sent_body = False
    disconnect = asyncio.Event()

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        pass

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/v1/ask", "raw_path": b"/v1/ask", "query_string": b"",
        "root_path": "", "server": ("relay", 80), "client": ("1.2.3.4", 1),
        "headers": [(b"authorization", f"Bearer {TOKEN}".encode()), (b"content-type", b"application/json")],
    }
    call = asyncio.create_task(app(scope, receive, send))
    await asyncio.wait_for(brain.started.wait(), 2)
    disconnect.set()
    await asyncio.wait_for(call, 2)
    assert brain.cancelled
    brain.hang = False
    async with client_for(app) as c:
        r = await c.post("/v1/ask", json={"text": "二"}, headers=AUTH)
    assert r.status_code == 200


async def test_access_log_has_time_path_status_and_user_agent(tmp_path, caplog):
    app = create_app(make_settings(tmp_path), FakeBrain())
    with caplog.at_level("INFO", logger="relay.access"):
        async with client_for(app) as c:
            await c.get("/v1/health", headers={**AUTH, "User-Agent": "RokidGlasses/2"})
    lines = [r.getMessage() for r in caplog.records if r.name == "relay.access"]
    assert len(lines) == 1
    assert "GET /v1/health 200" in lines[0]
    assert "RokidGlasses/2" in lines[0]
    assert TOKEN not in lines[0]  # 不记口令


async def raw_get(app, target: str):
    """直接按 ASGI 发一个请求，target 原样当请求行里的地址（httpx 发不出绝对地址写法）。"""
    path = target.encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": target, "raw_path": path, "query_string": b"", "root_path": "",
        "headers": [(b"host", b"192.168.31.120:8787"), (b"authorization", AUTH["Authorization"].encode())],
        "client": ("192.168.31.112", 1), "server": ("192.168.31.120", 8787),
    }
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, body


async def test_absolute_form_target_from_glasses_is_routed(tmp_path):
    # 眼镜在局域网直连时，请求行写的是完整网址：GET http://192.168.31.120:8787/v1/health
    app = create_app(make_settings(tmp_path), FakeBrain())
    status, body = await raw_get(app, "http://192.168.31.120:8787/v1/health")
    assert status == 200, body
    assert json.loads(body)["ok"] is True


async def test_normal_target_still_routed(tmp_path):
    app = create_app(make_settings(tmp_path), FakeBrain())
    status, _ = await raw_get(app, "/v1/health")
    assert status == 200
