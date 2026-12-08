# assistant-relay

眼镜 DeepSeek 助手的中转站，跑在 Mac mini 上：给眼镜开 `/v1/*` HTTPS 接口（经 Cloudflare 隧道），背后用 DeepSeek Harness 当大脑，并提供只在本机的「眼镜能力」MCP。

设计：`docs/superpowers/specs/2026-12-08-glasses-deepseek-assistant-design.md`

```bash
uv run pytest -q
```
