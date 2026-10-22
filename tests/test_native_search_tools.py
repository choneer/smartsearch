"""Regression coverage for opt-in OpenAI Responses native web search."""
import json

import httpx
import pytest

from smart_search.config import config
from smart_search import service
from smart_search.providers.openai_compatible import OpenAICompatibleSearchProvider
from smart_search.sources import split_answer_and_sources, model_answer_problem


def provider(**kwargs):
    return OpenAICompatibleSearchProvider(
        "https://relay.example/v1", "test-key", "test-model",
        api_mode="responses", search_tools=["web_search"], **kwargs,
    )


def search_output(status="completed"):
    return {"type": "web_search_call", "id": "ws_1", "status": status,
            "action": {"type": "search", "query": "release", "sources": [
                {"type": "url", "url": "https://example.com", "title": "Candidate"},
                {"url": "https://second.example.com"},
                {"url": "file:///secret"}, {"url": 42}, None,
            ]}}


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("choice", ["auto", "required"])
async def test_only_search_attaches_tools(monkeypatch, stream, choice):
    instance = provider(stream=stream, search_tool_choice=choice)
    payloads = []

    async def execute(headers, payload, ctx):
        payloads.append(payload)
        return "1"

    monkeypatch.setattr(instance, "_execute_with_transport_fallback", execute)
    await instance.search("release")
    await instance.synthesize("release", [])
    await instance.fetch("https://example.com")
    monkeypatch.setattr(instance, "_execute_completion_with_retry", execute)
    await instance.describe_url("https://example.com")
    await instance.rank_sources("release", "1. https://example.com", 1)
    assert payloads[0]["tools"] == [{"type": "web_search"}]
    assert payloads[0]["tool_choice"] == choice
    assert payloads[0]["include"] == ["web_search_call.action.sources"]
    assert payloads[0]["stream"] is stream
    for payload in payloads[1:]:
        assert not {"tools", "tool_choice", "include"}.intersection(payload)


@pytest.mark.parametrize("kwargs", [
    {"api_mode": "chat-completions", "search_tools": ["web_search"]},
    {"api_mode": "responses", "search_tools": ["x_search"]},
    {"api_mode": "responses", "search_tool_choice": "invalid"},
])
def test_invalid_tool_configuration_rejected(kwargs):
    with pytest.raises(ValueError):
        OpenAICompatibleSearchProvider("https://example.com", "test-key", **kwargs)


def test_config_validation_and_provider_wiring(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_URL", "https://relay.example/v1")
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_MODE", "responses")
    monkeypatch.setenv("OPENAI_COMPATIBLE_SEARCH_TOOLS", "web_search")
    monkeypatch.setenv("OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE", "required")
    configs = service._main_search_provider_configs(providers="openai-compatible")
    instance = service._main_search_providers(configs, "off")[0]
    assert instance.search_tools == ["web_search"]
    assert instance.search_tool_choice == "required"
    info = config.get_config_info()
    assert info["OPENAI_COMPATIBLE_SEARCH_TOOLS"] == "web_search"
    assert info["OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE"] == "required"
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_MODE", "chat-completions")
    with pytest.raises(ValueError, match="requires"):
        service._main_search_provider_configs(providers="openai-compatible")
    assert any("requires" in error for error in config.get_config_info()["config_parameter_errors"])


@pytest.mark.parametrize("key,value", [
    ("OPENAI_COMPATIBLE_SEARCH_TOOLS", "x_search"),
    ("OPENAI_COMPATIBLE_SEARCH_TOOLS", "web_search,x_search"),
    ("OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE", "none"),
])
def test_config_write_rejects_unsupported_values(key, value):
    with pytest.raises(ValueError):
        config._validate_config_value(key, value)


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_completed_search_sources_merge_with_citations(stream):
    instance = provider()
    output = [search_output(), {"type": "message", "content": [
        {"type": "output_text", "text": "Found a release.", "annotations": [
            {"type": "url_citation", "url": "https://example.com", "title": "Cited"}
        ]}
    ]}]
    data = {"status": "completed", "output": output}
    if stream:
        class Response:
            async def aiter_lines(self):
                yield "data: " + json.dumps({"type": "response.output_item.done", "item": output[0]})
                yield "data: " + json.dumps({"type": "response.completed", "response": data})
        result = await instance._parse_streaming_response(Response())
    else:
        response = httpx.Response(200, json=data)
        result = await instance._parse_completion_response(response)
    answer, sources = split_answer_and_sources(result)
    assert answer == "Found a release."
    assert [s["url"] for s in sources] == ["https://example.com", "https://second.example.com"]
    assert sources[0]["title"] == "Cited"


@pytest.mark.parametrize("status", ["failed", "in_progress", "incomplete", None])
def test_failed_or_unfinished_tools_are_not_source_evidence(status):
    text, sources = provider()._extract_responses_content({"output_text": "Answer", "output": [search_output(status)]})
    assert text == "Answer"
    assert sources == []
    assert model_answer_problem(text, sources)[0] == "no_sources"


def test_tool_event_without_answer_cannot_make_successful_content():
    instance = provider()
    text, sources = instance._extract_responses_content({"output": [search_output()]})
    assert instance._append_sources(text, sources) == ""


@pytest.mark.asyncio
async def test_upstream_rejection_does_not_silently_remove_tools(monkeypatch):
    instance = provider()
    captured = []
    async def execute(headers, payload, ctx):
        captured.append(payload)
        raise httpx.HTTPStatusError("unsupported tool", request=httpx.Request("POST", instance._api_endpoint()), response=httpx.Response(400))
    monkeypatch.setattr(instance, "_execute_completion_with_retry", execute)
    with pytest.raises(httpx.HTTPStatusError):
        await instance.search("release")
    assert len(captured) == 1
    assert captured[0]["tools"] == [{"type": "web_search"}]


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal_has_message", [True, False])
async def test_stream_preserves_tool_candidates_when_terminal_omits_tools(terminal_has_message):
    message = {"type": "message", "content": [{"type": "output_text", "text": "Release found.",
        "annotations": [{"type": "url_citation", "url": "https://example.com", "title": "Cited"}]}]}
    class Response:
        async def aiter_lines(self):
            for item in [search_output(), message]:
                yield "data: " + json.dumps({"type": "response.output_item.done", "item": item})
            yield "data: " + json.dumps({"type": "response.completed", "response": {
                "status": "completed", "output": [message] if terminal_has_message else []}})
    answer, sources = split_answer_and_sources(await provider()._parse_streaming_response(Response()))
    assert answer == "Release found."
    assert [s["url"] for s in sources] == ["https://example.com", "https://second.example.com"]
    assert sources[0]["title"] == "Cited"


@pytest.mark.asyncio
async def test_failed_terminal_tool_overrides_completed_stream_candidates():
    class Response:
        async def aiter_lines(self):
            yield "data: " + json.dumps({"type": "response.output_item.done", "item": search_output()})
            yield "data: " + json.dumps({"type": "response.completed", "response": {
                "status": "completed", "output_text": "No results", "output": [search_output("failed")]}})
    answer, sources = split_answer_and_sources(await provider()._parse_streaming_response(Response()))
    assert answer == "No results"
    assert sources == []


@pytest.mark.asyncio
async def test_diagnose_shape_sends_configured_tools(monkeypatch):
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_MODE", "responses")
    monkeypatch.setenv("OPENAI_COMPATIBLE_SEARCH_TOOLS", "web_search")
    monkeypatch.setenv("OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE", "required")
    captured = []
    async def post(client, url, **kwargs):
        captured.append(kwargs["json"])
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "status": "completed", "output_text": "ok"})
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    result = await service._probe_openai_compatible_search_shape(
        "https://relay.example/v1", "test-key", "test-model", api_mode="responses", stream=False, timeout_seconds=3)
    assert result["status"] == "ok"
    assert captured[0]["tools"] == [{"type": "web_search"}]
    assert captured[0]["tool_choice"] == "required"


def test_config_feature_can_be_saved_and_disabled():
    config.update_config_values({"OPENAI_COMPATIBLE_API_MODE": "responses",
        "OPENAI_COMPATIBLE_SEARCH_TOOLS": "web_search", "OPENAI_COMPATIBLE_SEARCH_TOOL_CHOICE": "required"})
    assert config.openai_compatible_search_tools == ["web_search"]
    assert config.openai_compatible_search_tool_choice == "required"
    config.update_config_values(unset_keys=["OPENAI_COMPATIBLE_SEARCH_TOOLS"])
    assert config.openai_compatible_search_tools == []
