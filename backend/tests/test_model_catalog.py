"""Catalog discovery must not leak saved credentials or silently accept partial lists."""

import asyncio

import httpx
import pytest

from app import llm, model_catalog, settings


@pytest.fixture
def transport(monkeypatch):
    original = httpx.AsyncClient

    def install(handler):
        monkeypatch.setattr(model_catalog.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))

    return install


def test_openai_unsaved_settings_are_used_without_saving(client, saved_settings, transport):
    saved_settings({"provider": "openai", "base_url": "https://old.example/v1", "api_key": "old-secret"})

    def handler(req):
        assert str(req.url) == "https://new.example/custom/v1/models"
        assert req.headers["authorization"] == "Bearer new-secret"
        return httpx.Response(200, json={"data": [
            {"id": "z-model", "owned_by": "vendor"}, {"id": "a-model"}, {"id": "z-model"},
            {"id": ""}, {"id": 1}, None,
        ]})

    transport(handler)
    r = client.post("/api/settings/models", json={"provider": "openai", "base_url": "https://new.example/custom/v1/", "api_key": "new-secret"})
    assert r.status_code == 200
    assert [m["id"] for m in r.json()["models"]] == ["a-model", "z-model"]
    assert settings.load()["llm"]["base_url"] == "https://old.example/v1"
    assert "secret" not in r.text


@pytest.mark.parametrize("auth,header", [("x-api-key", "x-api-key"), ("bearer", "authorization")])
@pytest.mark.parametrize("base", ["https://provider.example", "https://provider.example/v1/"])
def test_anthropic_pagination_and_saved_key(client, saved_settings, transport, auth, header, base):
    saved_settings({"provider": "anthropic", "base_url": base, "api_key": "saved-secret-123", "auth": auth})
    calls = []

    def handler(req):
        calls.append(req)
        assert req.url.path == "/v1/models"
        assert req.headers["anthropic-version"] == "2023-06-01"
        assert req.headers[header].endswith("saved-secret-123")
        if len(calls) == 1:
            return httpx.Response(200, json={"data": [{"id": "b", "display_name": "Model B"}], "has_more": True, "last_id": "b"})
        assert req.url.params["after_id"] == "b"
        return httpx.Response(200, json={"data": [{"id": "a"}], "has_more": False})

    transport(handler)
    r = client.post("/api/settings/models", json={"api_key": "save••••••-123"})
    assert r.status_code == 200
    assert r.json()["models"][1]["name"] == "Model B"
    assert len(calls) == 2


def test_catalog_refuses_to_move_masked_key(client, saved_settings, transport):
    saved_settings({"api_key": "stored-secret-123", "base_url": "https://original.example"})
    transport(lambda req: pytest.fail("must not make a request"))
    r = client.post("/api/settings/models", json={"base_url": "https://other.example", "api_key": "stor••••••-123"})
    assert r.status_code == 400
    assert "重新填写 API Key" in r.json()["detail"]


@pytest.mark.parametrize("status", [301, 401, 403, 404, 405, 429, 500])
def test_errors_are_safe_and_redirects_not_followed(client, saved_settings, transport, status):
    saved_settings({"api_key": "secret-123", "base_url": "https://provider.example"})
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(status, text="secret-123", headers={"location": "https://evil.example"})

    transport(handler)
    r = client.post("/api/settings/models")
    assert r.status_code == 400
    assert str(status) in r.json()["detail"]
    assert "secret-123" not in r.text
    assert len(calls) == 1


@pytest.mark.parametrize("body", [[], {}, {"data": "wrong"}, {"data": [], "has_more": True},
                                  {"data": [], "has_more": True, "last_id": "repeat"}])
def test_invalid_catalogs_and_pagination(client, saved_settings, transport, body):
    saved_settings({"api_key": "secret-123"})
    transport(lambda req: httpx.Response(200, json=body))
    assert client.post("/api/settings/models").status_code == 400


@pytest.mark.parametrize("url", ["ftp://host/path", "not a url", "https://user:password@host", "https://host?key=secret", "https://host/#fragment"])
def test_invalid_urls(client, transport, url):
    transport(lambda req: pytest.fail("must not make a request"))
    r = client.post("/api/settings/models", json={"api_key": "secret", "base_url": url})
    assert r.status_code == 400


def test_empty_catalog(client, saved_settings, transport):
    saved_settings({"api_key": "secret-123"})
    transport(lambda req: httpx.Response(200, json={"data": []}))
    assert client.post("/api/settings/models").json() == {"models": []}


def test_missing_key(client, transport):
    transport(lambda req: pytest.fail("must not make a request"))
    assert "API Key" in client.post("/api/settings/models").json()["detail"]


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_network_errors_do_not_expose_credentials(client, saved_settings, transport, error):
    saved_settings({"api_key": "secret-123"})

    def handler(req):
        raise error("secret-123", request=req)

    transport(handler)
    r = client.post("/api/settings/models")
    assert r.status_code == 400
    assert "secret-123" not in r.text


def test_non_json_and_large_responses(client, saved_settings, transport, monkeypatch):
    saved_settings({"api_key": "secret-123"})
    transport(lambda req: httpx.Response(200, text="<html>login</html>"))
    assert client.post("/api/settings/models").status_code == 400
    monkeypatch.setattr(model_catalog, "MAX_BYTES", 16)
    transport(lambda req: httpx.Response(200, content=b"x" * 17))
    assert "响应过大" in client.post("/api/settings/models").json()["detail"]


def test_pagination_is_bounded(saved_settings, transport, monkeypatch):
    saved_settings({"api_key": "secret-123"})
    monkeypatch.setattr(model_catalog, "MAX_PAGES", 1)
    transport(lambda req: httpx.Response(200, json={"data": [], "has_more": True, "last_id": "next"}))
    with pytest.raises(llm.LLMError, match="分页过多"):
        asyncio.run(model_catalog.fetch())
