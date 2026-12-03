import asyncio
from unittest.mock import Mock, patch

import pytest
import requests

from multi_agent_framework.agentlib import ollama


def _response(prompt_tokens=None, response_tokens=None, load_duration=None):
    response = Mock()
    response.json.return_value = {
        "message": {"content": "ok"},
        "prompt_eval_count": prompt_tokens,
        "eval_count": response_tokens,
        "load_duration": load_duration,
    }
    return response


def _tags(*models):
    response = Mock()
    response.json.return_value = {"models": [
        {"name": name, "size": size} for name, size in models
    ]}
    return response


def test_call_metrics_follow_async_context_and_are_isolated():
    async def run_turn(model):
        with ollama.collect_call_metrics() as calls:
            await asyncio.to_thread(ollama.chat, [], modelo=model)
            await asyncio.to_thread(ollama.chat, [], modelo=model)
        return calls

    async def run_both():
        return await asyncio.gather(run_turn("first"), run_turn("second"))

    with (
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", return_value=_response(12, 3, 250000000)),
        patch.object(ollama.requests, "get", return_value=_tags(
            ("first:latest", 4096), ("second:latest", 8192),
        )) as get,
    ):
        first, second = asyncio.run(run_both())

    assert [call["model"] for call in first] == ["first", "first"]
    assert [call["model"] for call in second] == ["second", "second"]
    for call in first + second:
        assert (call["prompt_tokens"], call["response_tokens"]) == (12, 3)
        assert call["model_size_bytes"] == (4096 if call["model"] == "first" else 8192)
        assert call["load_seconds"] == 0.25
        assert call["seconds"] >= 0
        assert call["completed"] is True
    assert ollama._CALL_METRICS.get() is None
    assert get.call_count == 4
    get.assert_called_with("http://localhost:11434/api/tags", timeout=2)


def test_failed_call_and_unavailable_measurements_are_not_reported_as_zero():
    with (
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", side_effect=[
            _response(), requests.exceptions.Timeout("timeout"),
        ]),
        patch.object(ollama.requests, "get", side_effect=requests.exceptions.Timeout("unavailable")),
        ollama.collect_call_metrics() as calls,
    ):
        assert ollama.chat([]) == {"content": "ok"}
        with pytest.raises(requests.exceptions.Timeout):
            ollama.chat([])

    assert [call["completed"] for call in calls] == [True, False]
    assert all(call["prompt_tokens"] is None for call in calls)
    assert all(call["response_tokens"] is None for call in calls)
    assert all(call["model_size_bytes"] is None for call in calls)
    assert all(call["load_seconds"] is None for call in calls)


@pytest.mark.parametrize("tags", [
    {"models": []},
    {"models": [{"name": "other:latest", "size": 123}]},
    {"models": [{"name": "default:latest", "size": 0}]},
    {"models": [{"name": [], "size": 123}]},
    {"models": "invalid"},
])
def test_missing_or_invalid_model_size_is_unavailable(tags):
    response = Mock()
    response.json.return_value = tags
    with patch.object(ollama.requests, "get", return_value=response):
        assert ollama._model_size_bytes("http://remote:11434", "default") is None


def test_model_size_uses_remote_endpoint_and_exact_tag():
    with patch.object(
        ollama.requests, "get", return_value=_tags(
            ("registry:5000/model:latest", 10), ("registry:5000/model:other", 20),
        ),
    ) as get:
        assert ollama._model_size_bytes("http://remote:11434", "registry:5000/model:other") == 20
        assert ollama._model_size_bytes("http://remote:11434", "registry:5000/model") == 10
    get.assert_called_with("http://remote:11434/api/tags", timeout=2)


@pytest.mark.parametrize("duration, expected", [(0, 0), (-1, None), ("100", None), (True, None)])
def test_load_time_missing_or_invalid_values(duration, expected):
    with (
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", return_value=_response(load_duration=duration)),
        patch.object(ollama.requests, "get", return_value=_tags(("default:latest", 10))),
        ollama.collect_call_metrics() as calls,
    ):
        ollama.chat([])
    assert calls[0]["load_seconds"] == expected
