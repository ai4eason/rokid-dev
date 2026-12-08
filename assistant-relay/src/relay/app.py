"""眼镜访问的 HTTPS 接口（经隧道对外，只监听 127.0.0.1）。"""
import asyncio
import contextlib
import hmac
import logging
import time
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

from . import events
from .brain import ActiveRequest, AskContext, Brain, Location
from .config import Settings
from .limits import DailyCounter


class LocationBody(BaseModel):
    lat: float
    lon: float
    accuracy: float | None = None


class AskBody(BaseModel):
    text: str
    location: LocationBody | None = None

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text 不能为空")
        return v


class ConfirmBody(BaseModel):
    id: str
    approve: bool


_access = logging.getLogger("relay.access")


def origin_form(scope: dict) -> dict:
    """眼镜在局域网直连时请求行写完整网址（GET http://host:port/v1/health），改回只有路径的写法再路由。"""
    path = scope.get("path") or ""
    if not path.startswith(("http://", "https://")):
        return scope
    parts = urlsplit(path)
    new_path = parts.path or "/"
    scope = dict(scope, path=new_path, raw_path=new_path.encode())
    if parts.query and not scope.get("query_string"):
        scope["query_string"] = parts.query.encode()
    return scope


class AccessLog:
    """纯 ASGI 访问日志：方法、路径、状态码、耗时、User-Agent（不记口令），流式响应也不受影响。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        scope = origin_form(scope)
        start = time.monotonic()
        status = {"code": 0}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ua = dict(scope.get("headers") or []).get(b"user-agent", b"-").decode("latin-1")[:120]
            _access.info("%s %s %s %dms ua=%s", scope["method"], scope["path"], status["code"],
                         (time.monotonic() - start) * 1000, ua)


def create_app(settings: Settings, brain: Brain) -> FastAPI:
    app = FastAPI(title="assistant-relay")
    app.add_middleware(AccessLog)
    lock = asyncio.Lock()
    counter = DailyCounter(settings.state_dir / "daily.json", settings.daily_limit)
    expected = f"Bearer {settings.relay_token}".encode()

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not authorization or not hmac.compare_digest(authorization.encode(), expected):
            raise HTTPException(status_code=401, detail="口令不对")

    auth = [Depends(require_token)]

    @app.get("/v1/health", dependencies=auth)
    async def health():
        return {"ok": True, "harnessVersion": brain.version}

    @app.post("/v1/ask", dependencies=auth)
    async def ask(body: AskBody):
        if lock.locked():
            raise HTTPException(status_code=409, detail="上一个问题还在处理")
        await lock.acquire()
        if not counter.try_take():
            lock.release()
            raise HTTPException(status_code=429, detail="今天额度用完了")

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        location = Location(**body.location.model_dump()) if body.location else None
        ctx = AskContext(location=location, emit=lambda ev: loop.call_soon_threadsafe(queue.put_nowait, ev))

        async def stream():
            ActiveRequest.current = ctx
            task = asyncio.create_task(asyncio.wait_for(brain.ask(body.text, ctx), settings.ask_timeout_s))
            try:
                while True:
                    getter = asyncio.create_task(queue.get())
                    finished, _ = await asyncio.wait({getter, task}, return_when=asyncio.FIRST_COMPLETED)
                    if getter in finished:
                        yield events.to_sse(getter.result())
                        continue
                    getter.cancel()
                    await asyncio.sleep(0)  # 让线程里排队的 emit 先落进队列
                    while not queue.empty():
                        yield events.to_sse(queue.get_nowait())
                    try:
                        yield events.to_sse(events.done(task.result()))
                    except TimeoutError:
                        yield events.to_sse(events.error("这次太久了，请再问一次"))
                    except Exception as exc:  # noqa: BLE001 — 任何错误都要变成眼镜能播报的事件
                        yield events.to_sse(events.error(f"出错了：{exc}"))
                    break
            finally:
                if not task.done():
                    task.cancel()
                    with contextlib.suppress(BaseException):
                        await task
                ActiveRequest.current = None
                lock.release()

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.post("/v1/confirm", dependencies=auth)
    async def confirm(body: ConfirmBody):
        if not brain.resolve_confirm(body.id, body.approve):
            raise HTTPException(status_code=404, detail="没有这个待确认的操作")
        return {"ok": True}

    @app.post("/v1/new-topic", dependencies=auth)
    async def new_topic():
        await brain.new_topic()
        return {"ok": True}

    return app
