"""「眼镜能力」MCP：给 Harness 用的取位置、发起导航。只监听 127.0.0.1，隧道不指向它。"""
from mcp.server.mcpserver import MCPServer

from . import events
from .brain import ActiveRequest
from .coords import wgs84_to_gcj02

TRAVEL_MODES = ("walking", "cycling", "driving")


def get_user_location() -> dict:
    """取用户眼镜这次提问时的位置，已换算成高德用的 GCJ-02 坐标；拿不到时返回 error。"""
    ctx = ActiveRequest.current
    if ctx is None or ctx.location is None:
        return {"error": "眼镜这次没有提供位置"}
    lat, lon = wgs84_to_gcj02(ctx.location.lat, ctx.location.lon)
    return {"lat": lat, "lon": lon, "accuracy": ctx.location.accuracy, "coord": "GCJ-02"}


def start_navigation(name: str, poi_id: str = "", address: str = "", travel_mode: str = "walking") -> str:
    """请用户眼镜发起系统导航（用户单击确认后才开始）。

    name: 目的地名称；poi_id: 高德 POI id（优先）；address: 完整地址（没有 POI id 时用）；
    travel_mode: walking / cycling / driving。
    """
    ctx = ActiveRequest.current
    if ctx is None:
        return "现在没有进行中的对话，无法导航"
    if poi_id:
        destination = {"type": "poi", "provider": "amap", "id": poi_id}
    elif address:
        destination = {"type": "address", "address": address}
    else:
        return "需要 poi_id 或 address 其中一个"
    mode = travel_mode if travel_mode in TRAVEL_MODES else "walking"
    ctx.emit(events.navigate(destination, mode, name))
    return "已发到眼镜，等用户单击确认"


def build_server() -> MCPServer:
    server = MCPServer(name="glasses", instructions="用户戴的 Rokid 眼镜的能力：位置与系统导航。")
    server.tool()(get_user_location)
    server.tool()(start_navigation)
    return server


async def serve(port: int) -> None:
    await build_server().run_streamable_http_async(host="127.0.0.1", port=port)
