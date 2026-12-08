"""用 DeepSeek Harness 实现 Brain：会话续接、流式转事件、审批转给眼镜确认。"""
import asyncio
import concurrent.futures
import importlib.metadata
import json
import logging
import threading
import uuid
from pathlib import Path
from typing import Callable

from . import events
from .brain import AskContext
from .config import Settings
from .harness_config import write_patch

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")
TIME_ZONE = "Asia/Shanghai"

_LABELS = {"mcp__amap__": "高德地图", "mcp__memory__": "记忆", "mcp__glasses__": "眼镜"}
_BUILTIN = {"list_mcp_resources", "read_mcp_resource", "list_mcp_resource_templates"}


def tool_label(name: str) -> str:
    for prefix, label in _LABELS.items():
        if name.startswith(prefix):
            return label
    if name in _BUILTIN:
        return "工具"
    if name.startswith("mcp__"):
        return name.split("__")[1]
    return name


def message_text(data: dict) -> str:
    """assistant/message 里给用户看的文字（不含思考和工具调用）。"""
    content = (data.get("message") or {}).get("content") or []
    return "".join(b.get("text") or "" for b in content if isinstance(b, dict) and b.get("type") == "text")


def default_factory(settings: Settings, patch: Path):
    from deepseek_harness import DeepSeekHarness

    env = {"DSH_PERMISSION_MODE": settings.permission_mode}
    if settings.node_bin:
        env["PATH"] = f"{settings.node_bin}:/usr/bin:/bin:/usr/sbin:/sbin"
    return DeepSeekHarness(
        dsh_home=str(settings.dsh_home), cwd=str(settings.workspace), profile="sdk",
        provider="deepseek-official", model="deepseek-v4-flash", patches=(str(patch),),
        api_key=settings.deepseek_api_key or None, approval_requests=True, env=env,
    )


class HarnessBrain:
    def __init__(self, settings: Settings, factory: Callable = default_factory):
        self.settings = settings
        self.factory = factory
        self.version = f"deepseek-harness-sdk {importlib.metadata.version('deepseek-harness-sdk')}"
        self._harness = None
        self._session = None
        self._fresh = False
        self._ctx: AskContext | None = None
        self._busy = threading.Lock()
        self._start_lock = threading.Lock()
        self._pending: dict[str, concurrent.futures.Future] = {}
        self._state_file = settings.state_dir / "session.json"

    # ---- 启动与会话 ----
    def _ensure_started(self) -> None:
        with self._start_lock:
            if self._harness is not None:
                return
            self.settings.workspace.mkdir(parents=True, exist_ok=True)
            self.settings.dsh_home.mkdir(parents=True, exist_ok=True)
            patch = write_patch(self.settings, self.settings.state_dir / "assistant.patch.yml")
            harness = self.factory(self.settings, patch)
            harness.start()
            self._harness = harness
            threading.Thread(target=self._serve_requests, name="harness-approvals", daemon=True).start()
            self._load_session()

    def _load_session(self) -> None:
        try:
            saved = json.loads(self._state_file.read_text())["id"]
        except (FileNotFoundError, ValueError, KeyError):
            self._new_session()
            return
        try:
            self._session = self._harness.resume_session(saved, {"permission_mode": self.settings.permission_mode})
            self._fresh = False
        except Exception:  # noqa: BLE001
            log.exception("恢复会话 %s 失败，开新会话", saved)
            self._new_session()

    def _new_session(self) -> None:
        sid = f"glass-{uuid.uuid4().hex[:12]}"
        self._session = self._harness.start_session(sid)
        self._fresh = True
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(json.dumps({"id": sid}))

    # ---- Brain 接口 ----
    async def ask(self, text: str, ctx: AskContext) -> str:
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("上一个问题还在收尾，请稍等再问")
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()

        def settle(setter, value):
            if not fut.done():
                setter(value)

        def work():
            try:
                result = self._ask_sync(text, ctx)
                loop.call_soon_threadsafe(settle, fut.set_result, result)
            except BaseException as exc:  # noqa: BLE001
                loop.call_soon_threadsafe(settle, fut.set_exception, exc)
            finally:
                self._ctx = None
                self._busy.release()

        threading.Thread(target=work, name="harness-ask", daemon=True).start()
        return await fut

    def _ask_sync(self, text: str, ctx: AskContext) -> str:
        self._ensure_started()
        self._ctx = ctx
        session = self._session
        prompt = f"{PROMPT}\n\n用户：{text}" if self._fresh else text

        # Harness 不推逐字片段，每一步说完才给一条 assistant/message：按步推整段文字。
        said = {"any": False, "status": None}

        def on_note(note) -> None:
            if note.method != "session.event" or note.payload.get("sessionId") != session.id:
                return
            event = note.payload.get("event") or {}
            data = event.get("data") or {}
            if event.get("type") == "assistant/message":
                text = message_text(data).strip()
                if text:
                    ctx.emit(events.delta(("\n" if said["any"] else "") + text))
                    said["any"] = True
                    said["status"] = None
            elif event.get("type") == "tool/call" and data.get("name"):
                status = f"正在用{tool_label(data['name'])}…"
                if status != said["status"]:
                    ctx.emit(events.status(status))
                    said["status"] = status

        result = session.run(prompt, on_notification=on_note, time_zone=TIME_ZONE)
        self._fresh = False
        if result.finish_reason == "error":
            raise RuntimeError("Harness 这次出错了")
        return (result.final_response or "").strip()

    async def new_topic(self) -> None:
        def work():
            self._ensure_started()
            self._new_session()
        await asyncio.to_thread(work)

    def resolve_confirm(self, confirm_id: str, approve: bool) -> bool:
        fut = self._pending.pop(confirm_id, None)
        if fut is None or fut.done():
            return False
        fut.set_result(approve)
        return True

    # ---- 审批 ----
    def _serve_requests(self) -> None:
        client = self._harness.client
        while True:
            try:
                req = client.next_request()
            except Exception:  # noqa: BLE001 — 运行时关闭
                return
            if req.method != "approval/request":
                client.respond_error(req.id, code=-32601, message="Unsupported client request")
                continue
            payload = req.payload or {}
            approve = self._ask_user(tool_label(str(payload.get("toolName", ""))), payload.get("reason"))
            client.respond(req.id, {"outcome": "allowed-once" if approve else "rejected"})

    def _ask_user(self, tool: str, reason: str | None) -> bool:
        ctx = self._ctx
        if ctx is None:
            return False
        cid = uuid.uuid4().hex[:8]
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._pending[cid] = fut
        ctx.emit(events.confirm(cid, f"{tool}：{reason}" if reason else tool))
        try:
            return bool(fut.result(timeout=self.settings.confirm_timeout_s))
        except concurrent.futures.TimeoutError:
            return False
        finally:
            self._pending.pop(cid, None)

    def close(self) -> None:
        if self._harness is not None:
            self._harness.close()
