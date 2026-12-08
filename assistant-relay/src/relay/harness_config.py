"""生成给 Harness 的 Cordis 补丁：接高德、眼镜能力、记忆三个 MCP。文件含 key，权限 600。"""
import os
from pathlib import Path

import yaml

from .config import Settings

MCP_CLIENT = "@deepseek-ai/dsh-mcp-client"


def write_patch(settings: Settings, path: Path) -> Path:
    rows = []
    if settings.amap_key:
        rows.append({"id": "mcp-amap", "name": MCP_CLIENT, "config": {
            "serverName": "amap", "transport": "streamable-http",
            "url": f"https://mcp.amap.com/mcp?key={settings.amap_key}"}})
    rows.append({"id": "mcp-glasses", "name": MCP_CLIENT, "config": {
        "serverName": "glasses", "transport": "streamable-http",
        "url": f"http://127.0.0.1:{settings.mcp_port}/mcp"}})
    node_bin = settings.node_bin
    memory_env = {"MEMORY_FILE_PATH": str(settings.state_dir / "memory.jsonl")}
    if node_bin:
        memory_env["PATH"] = f"{node_bin}:/usr/bin:/bin"
    rows.append({"id": "mcp-memory", "name": MCP_CLIENT, "config": {
        "serverName": "memory", "transport": "stdio",
        "command": str(node_bin / "mcp-server-memory") if node_bin else "mcp-server-memory",
        "env": memory_env}})
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        yaml.safe_dump([{"insert": rows}], f, allow_unicode=True, sort_keys=False)
    os.chmod(path, 0o600)
    return path
