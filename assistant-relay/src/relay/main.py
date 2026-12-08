"""启动中转站：RELAY_HOST:8787（默认 127.0.0.1 只给隧道；0.0.0.0 时局域网也能直连）+ 127.0.0.1:8788（眼镜能力 MCP，只给本机 Harness）。"""
import asyncio
import logging

import uvicorn

from .app import create_app
from .config import Settings
from .glasses_mcp import serve as serve_mcp
from .harness_brain import HarnessBrain


def relay_server_config(settings: Settings, app) -> uvicorn.Config:
    return uvicorn.Config(app, host=settings.relay_host, port=settings.relay_port, log_level="info")


async def _main() -> None:
    settings = Settings()
    brain = HarnessBrain(settings)
    app = create_app(settings, brain)
    server = uvicorn.Server(relay_server_config(settings, app))
    try:
        await asyncio.gather(server.serve(), serve_mcp(settings.mcp_port))
    finally:
        brain.close()


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(_main())


if __name__ == "__main__":
    run()
