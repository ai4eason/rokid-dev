import pytest

from relay import glasses_mcp
from relay.brain import ActiveRequest, AskContext, Location
from relay.coords import wgs84_to_gcj02


@pytest.fixture
def active():
    sent = []
    ctx = AskContext(location=Location(lat=30.259, lon=120.13, accuracy=12), emit=sent.append)
    ActiveRequest.current = ctx
    yield ctx, sent
    ActiveRequest.current = None


def test_location_tool_converts(active):
    out = glasses_mcp.get_user_location()
    lat, lon = wgs84_to_gcj02(30.259, 120.13)
    assert out == {"lat": lat, "lon": lon, "accuracy": 12, "coord": "GCJ-02"}


def test_location_tool_without_location(active):
    ctx, _ = active
    ctx.location = None
    assert glasses_mcp.get_user_location() == {"error": "眼镜这次没有提供位置"}


def test_location_tool_without_active_request():
    ActiveRequest.current = None
    assert glasses_mcp.get_user_location() == {"error": "眼镜这次没有提供位置"}


def test_start_navigation_emits_poi(active):
    _, sent = active
    msg = glasses_mcp.start_navigation(name="断桥", poi_id="B0FFG", address="杭州西湖断桥", travel_mode="cycling")
    assert msg == "已发到眼镜，等用户单击确认"
    assert sent == [{
        "type": "navigate",
        "destination": {"type": "poi", "provider": "amap", "id": "B0FFG"},
        "travel_mode": "cycling",
        "name": "断桥",
    }]


def test_start_navigation_address_fallback(active):
    _, sent = active
    glasses_mcp.start_navigation(name="断桥", address="杭州西湖断桥")
    assert sent[0]["destination"] == {"type": "address", "address": "杭州西湖断桥"}
    assert sent[0]["travel_mode"] == "walking"


def test_start_navigation_requires_target(active):
    _, sent = active
    msg = glasses_mcp.start_navigation(name="断桥")
    assert "poi_id" in msg and "address" in msg
    assert sent == []


def test_start_navigation_bad_mode_defaults_walking(active):
    _, sent = active
    glasses_mcp.start_navigation(name="断桥", poi_id="B0", travel_mode="flying")
    assert sent[0]["travel_mode"] == "walking"


def test_start_navigation_no_active_request():
    ActiveRequest.current = None
    assert glasses_mcp.start_navigation(name="断桥", poi_id="B0") == "现在没有进行中的对话，无法导航"


async def test_server_lists_both_tools():
    server = glasses_mcp.build_server()
    names = {t.name for t in await server.list_tools()}
    assert names == {"get_user_location", "start_navigation"}
