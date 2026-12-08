import stat

import yaml

from relay.harness_config import write_patch

from .test_app import make_settings


def test_patch_has_three_servers(tmp_path):
    s = make_settings(tmp_path, amap_key="AMAPKEY123", node_bin=tmp_path / "node" / "bin")
    path = write_patch(s, tmp_path / "state" / "assistant.patch.yml")
    doc = yaml.safe_load(path.read_text())
    rows = doc[0]["insert"]
    by_server = {r["config"]["serverName"]: r for r in rows}
    assert set(by_server) == {"amap", "glasses", "memory"}
    assert all(r["name"] == "@deepseek-ai/dsh-mcp-client" for r in rows)
    assert by_server["amap"]["config"]["transport"] == "streamable-http"
    assert "key=AMAPKEY123" in by_server["amap"]["config"]["url"]
    assert by_server["glasses"]["config"]["url"] == "http://127.0.0.1:8788/mcp"
    mem = by_server["memory"]["config"]
    assert mem["transport"] == "stdio"
    assert mem["command"] == str(tmp_path / "node" / "bin" / "mcp-server-memory")
    assert mem["env"]["MEMORY_FILE_PATH"] == str(tmp_path / "state" / "memory.jsonl")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_patch_without_amap_key_skips_amap(tmp_path):
    s = make_settings(tmp_path)
    doc = yaml.safe_load(write_patch(s, tmp_path / "p.yml").read_text())
    assert {r["config"]["serverName"] for r in doc[0]["insert"]} == {"glasses", "memory"}
