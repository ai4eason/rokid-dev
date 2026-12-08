"""「大脑」接口：中转站只认这个协议，Harness 或别的实现都可以换。"""
from dataclasses import dataclass
from typing import Callable, Protocol

from .events import Event


@dataclass(frozen=True)
class Location:
    """眼镜给的 WGS-84 坐标。"""
    lat: float
    lon: float
    accuracy: float | None = None


@dataclass
class AskContext:
    location: Location | None
    emit: Callable[[Event], None]  # 线程安全，可在任意线程调用


class Brain(Protocol):
    version: str

    async def ask(self, text: str, ctx: AskContext) -> str: ...

    async def new_topic(self) -> None: ...

    def resolve_confirm(self, confirm_id: str, approve: bool) -> bool: ...


class ActiveRequest:
    """当前正在处理的提问（同一时间最多一个），供眼镜能力 MCP 读取。"""
    current: AskContext | None = None
