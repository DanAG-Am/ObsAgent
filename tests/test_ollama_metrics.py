import asyncio
from unittest.mock import Mock, patch

import pytest
import requests

from multi_agent_framework.agentlib import ollama


def _response(prompt_tokens=None, response_tokens=None):
    response = Mock()
    response.json.return_value = {
        "message": {"content": "ok"},
        "prompt_eval_count": prompt_tokens,
        "eval_count": response_tokens,
    }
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
        patch.object(ollama.requests, "post", return_value=_response(12, 3)),
        patch.object(ollama.shutil, "disk_usage", return_value=Mock(used=4096)),
    ):
        first, second = asyncio.run(run_both())

    assert [call["model"] for call in first] == ["first", "first"]
    assert [call["model"] for call in second] == ["second", "second"]
    for call in first + second:
        assert (call["prompt_tokens"], call["response_tokens"]) == (12, 3)
        assert call["disk_used_bytes"] == 4096
        assert call["seconds"] >= 0
        assert call["completed"] is True
    assert ollama._CALL_METRICS.get() is None


def test_failed_call_and_unavailable_measurements_are_not_reported_as_zero():
    with (
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", side_effect=[
            _response(), requests.exceptions.Timeout("timeout"),
        ]),
        patch.object(ollama.shutil, "disk_usage", side_effect=OSError("unavailable")),
        ollama.collect_call_metrics() as calls,
    ):
        assert ollama.chat([]) == {"content": "ok"}
        with pytest.raises(requests.exceptions.Timeout):
            ollama.chat([])

    assert [call["completed"] for call in calls] == [True, False]
    assert all(call["prompt_tokens"] is None for call in calls)
    assert all(call["response_tokens"] is None for call in calls)
    assert all(call["disk_used_bytes"] is None for call in calls)
