"""测试用的假大脑：按脚本发事件、返回文字、卡住、抛错或等确认。"""
import asyncio

from relay import events
from relay.brain import AskContext


class FakeBrain:
    version = "fake-1"

    def __init__(self, script=None, reply="你好", hang=False, raise_exc=None, confirm=None):
        self.script = script or []
        self.reply = reply
        self.hang = hang
        self.raise_exc = raise_exc
        self.confirm = confirm  # (id, summary)：发 confirm 后等结果
        self.contexts: list[AskContext] = []
        self.new_topic_calls = 0
        self.confirm_result: bool | None = None
        self.cancelled = False
        self.started = asyncio.Event()
        self._pending: dict[str, asyncio.Future] = {}

    async def ask(self, text: str, ctx: AskContext) -> str:
        self.contexts.append(ctx)
        self.started.set()
        try:
            for ev in self.script:
                ctx.emit(ev)
            if self.raise_exc:
                raise self.raise_exc
            if self.confirm:
                cid, summary = self.confirm
                fut = asyncio.get_running_loop().create_future()
                self._pending[cid] = fut
                ctx.emit(events.confirm(cid, summary))
                self.confirm_result = await fut
            if self.hang:
                await asyncio.Event().wait()
            return self.reply
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def new_topic(self) -> None:
        self.new_topic_calls += 1

    def resolve_confirm(self, confirm_id: str, approve: bool) -> bool:
        fut = self._pending.pop(confirm_id, None)
        if fut is None or fut.done():
            return False
        fut.set_result(approve)
        return True
