"""Decision-provider isolation and Cloudflare wire contract."""
import json
import time

import httpx
import pytest

from smart_search import service
from smart_search.jev import CLEF_MODELS, JevClient, noul
from smart_search.provider_errors import ProviderCallError


@pytest.fixture
def clef(monkeypatch):
    monkeypatch.setenv("SMART_SEARCH_JEV_PROVIDER", "cloudflare")
    monkeypatch.setenv("SMART_SEARCH_JEV_CF_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("SMART_SEARCH_JEV_CF_API_TOKEN", "synthetic-clef-token")
    monkeypatch.setenv("TYPESAFE_API_KEY", "synthetic-typesafe-key")
    monkeypatch.setenv("TYPESAFE_API_URL", "https://other.invalid/v1")
    return service.config


def client(cfg):
    return JevClient(cfg.jev_settings(), time.monotonic() + 10)


async def judge(instance):
    return await instance.evaluate({"query": "docs"}, {"q": noul("Docs?", "yes", "no")}, "selection")


@pytest.mark.asyncio
@pytest.mark.parametrize("model", CLEF_MODELS)
async def test_cloudflare_wire_and_usage(clef, monkeypatch, model):
    if model != "clef-flash":
        monkeypatch.setenv("SMART_SEARCH_JEV_CF_MODEL", model)

    async def send(self, request, **kwargs):
        assert str(request.url) == "https://api.cloudflare.com/client/v4/accounts/" + "a" * 32 + "/ai/run"
        assert request.headers["authorization"] == "Bearer synthetic-clef-token"
        body = json.loads(request.content)
        assert body == {"model": "@cf/cloudflare/" + model, "input": {
            "state": {"query": "docs"}, "questions": {"q": noul("Docs?", "yes", "no")}}}
        answer = {"answers": {"q": {"type": "noul", "noul": 0.94}}, "usage": {"input_tokens": 62}}
        return httpx.Response(200, request=request, json={"success": True, "result": answer}
                              if model == "clef-flash" else answer)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    instance = client(clef)
    assert await judge(instance) == {"q": 0.94}
    assert instance.usage()["input_tokens"] == 62
    assert "synthetic-clef-token" not in repr(clef.get_config_info())
    assert service.intent_router_status()["provider"] == "cloudflare"


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["ACCOUNT_ID", "API_TOKEN"])
async def test_missing_credentials_never_borrow_typesafe(clef, monkeypatch, missing):
    monkeypatch.delenv("SMART_SEARCH_JEV_CF_" + missing)
    assert not service.intent_router_status()["configured"]
    with pytest.raises(ProviderCallError, match="Cloudflare"):
        await judge(client(clef))


@pytest.mark.parametrize("key,value", [("CF_ACCOUNT_ID", "../other"), ("CF_MODEL", "typesafe/jev"),
                                       ("PROVIDER", "unknown")])
def test_bad_configuration(clef, key, value):
    with pytest.raises(ValueError):
        clef.set_config_value("SMART_SEARCH_JEV_" + key, value)


@pytest.mark.asyncio
@pytest.mark.parametrize("code,expected", [(401, "auth_error"), (429, "rate_limited"), (503, "network_error"),
                                           (200, "parse_error"), (0, "timeout"), (302, "provider_error")])
async def test_errors_and_no_provider_switch(clef, monkeypatch, code, expected):
    calls = []

    async def send(self, request, **kwargs):
        calls.append(request.url.host)
        if not code:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(code, request=request, headers={"Location": "https://other.invalid"},
                              json={"errors": [{"message": "synthetic-clef-token"}]} if code != 200 else
                              {"result": {"answers": {"q": {"type": "noul", "noul": 1.2}}}})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    instance = client(clef)
    with pytest.raises(ProviderCallError) as error:
        await judge(instance)
    assert error.value.error_type == expected
    assert "synthetic-clef-token" not in str(instance.calls)
    assert calls == ["api.cloudflare.com"] * (3 if code == 429 else 1)
