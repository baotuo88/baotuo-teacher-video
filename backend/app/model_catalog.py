"""Read provider model catalogs with the same credential rules as connection testing."""

from __future__ import annotations

import asyncio
import json

import httpx

from . import llm

MAX_PAGES = 20
MAX_MODELS = 10000
MAX_BYTES = 4 * 1024 * 1024


async def fetch(override: dict | None = None) -> dict:
    cfg = llm.resolve_config(override)
    provider = cfg.get("provider")
    if provider not in ("openai", "anthropic"):
        raise llm.LLMError("不支持的接口格式，请选择 OpenAI 或 Anthropic")
    base = str(cfg.get("base_url") or "").strip().rstrip("/")
    try:
        url = httpx.URL(base)
    except httpx.InvalidURL:
        raise llm.LLMError("接口地址格式不正确") from None
    if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.query or url.fragment:
        raise llm.LLMError("请输入完整的 HTTP(S) 接口地址，不要包含账号、查询参数或片段")
    endpoint = base + ("/v1/models" if provider == "anthropic" and not base.endswith("/v1") else "/models")
    headers = {"accept": "application/json"}
    if provider == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    if provider == "anthropic" and cfg.get("auth") != "bearer":
        headers["x-api-key"] = cfg["api_key"]
    else:
        headers["authorization"] = f"Bearer {cfg['api_key']}"
    models: dict[str, dict] = {}
    cursor = None
    cursors: set[str] = set()
    try:
        # A catalog should be quick, even when generation uses a long timeout.
        async with asyncio.timeout(30), httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            for _ in range(MAX_PAGES):
                params = {"limit": 1000} if provider == "anthropic" else {}
                if cursor:
                    params["after_id"] = cursor
                async with client.stream("GET", endpoint, headers=headers, params=params) as response:
                    if response.status_code != 200:
                        messages = {
                            401: "鉴权失败，请检查 API Key 和鉴权方式",
                            403: "当前账号没有读取模型列表的权限",
                            404: "接口未提供模型列表，请检查接口地址或手动填写模型名",
                            405: "接口不支持读取模型列表，请手动填写模型名",
                            429: "请求过于频繁，请稍后重试",
                        }
                        message = messages.get(response.status_code, "获取模型列表失败，请检查接口或稍后重试")
                        # Do not echo upstream bodies or redirects: they may contain credentials.
                        raise llm.LLMError(f"{message}（HTTP {response.status_code}）")
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_BYTES:
                            raise llm.LLMError("模型列表响应过大，请手动填写模型名")
                    try:
                        body = json.loads(data)
                    except (ValueError, UnicodeError):
                        raise llm.LLMError("接口没有返回有效的 JSON 模型列表，请检查接口地址") from None
                if not isinstance(body, dict) or not isinstance(body.get("data"), list):
                    raise llm.LLMError("接口返回的模型列表格式不受支持，请手动填写模型名")
                for item in body["data"]:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
                        continue
                    model_id = item["id"].strip()
                    models[model_id] = {
                        "id": model_id,
                        "name": item.get("display_name") if isinstance(item.get("display_name"), str) else model_id,
                        "owned_by": item.get("owned_by") if isinstance(item.get("owned_by"), str) else "",
                    }
                    if len(models) > MAX_MODELS:
                        raise llm.LLMError("模型数量过多，请手动填写模型名")
                if body.get("has_more"):
                    cursor = body.get("last_id")
                    if not isinstance(cursor, str) or not cursor or cursor in cursors:
                        raise llm.LLMError("模型列表分页异常，请稍后重试或手动填写")
                    cursors.add(cursor)
                else:
                    return {"models": sorted(models.values(), key=lambda m: m["id"].casefold())}
            raise llm.LLMError("模型列表分页过多，请手动填写模型名")
    except (httpx.TimeoutException, TimeoutError):
        raise llm.LLMError("获取模型列表超时，请稍后重试或手动填写模型名") from None
    except httpx.RequestError:
        raise llm.LLMError("无法连接模型接口，请检查地址、网络和代理配置") from None
