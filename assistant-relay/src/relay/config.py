"""中转站配置：从 .env / 环境变量读取。"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    relay_token: str
    daily_limit: int = 300
    ask_timeout_s: float = 120
    confirm_timeout_s: float = 35
    state_dir: Path
    dsh_home: Path
    workspace: Path
    deepseek_api_key: str = ""
    amap_key: str = ""
    mcp_port: int = 8788
    node_bin: Path | None = None  # Mac mini 上 node 与 mcp-server-memory 所在目录
    relay_port: int = 8787
    relay_host: str = "127.0.0.1"  # 只给隧道用；设 0.0.0.0 让局域网里的眼镜直连（仍要口令）
    permission_mode: str = "read-only"  # Harness 沙箱：read-only / workspace-write
