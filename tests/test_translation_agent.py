# SPDX-License-Identifier: MIT
import json
from time import time
from unittest.mock import MagicMock

import httpx
import pytest
from azure.ai.projects import AIProjectClient
from azure.core.credentials import AccessToken
from openai import APIStatusError, OpenAI

from agents.translation import PROMPT, SCHEMA
from scripts import publish_translation_agent
from services import contextual_translation, translation_model
from services.config import ConfigurationError, ExternalServiceError
from services.translation_engines import config

AGENT_SETTINGS = ("FOUNDRY_PROJECT_ENDPOINT", "TRANSLATION_AGENT_NAME", "TRANSLATION_AGENT_VERSION")


class Credential:
    def get_token(self, *scopes, **kwargs):
        return AccessToken("test-token", int(time()) + 3600)


@pytest.fixture
def transport(monkeypatch):
    for name in AGENT_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TRANSLATION_MODEL_NAME", "test-model")
    monkeypatch.setenv("FOUNDRY_MODEL_ENDPOINT", "https://model.example.test/openai/v1/")
    monkeypatch.setenv("TRANSLATION_REASONING_EFFORT", "low")
    monkeypatch.setattr(translation_model, "credential", Credential)
    state = {"requests": [], "status": 200, "response_status": "completed", "text": json.dumps({
        "translations": [{"id": "segment-1", "text": "Bonjour", "decision": "translated", "rationale": ""}],
    })}

    def handle(request):
        state["requests"].append(request)
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"error": {"message": "unavailable"}})
        return httpx.Response(200, json={
            "id": "resp_test", "object": "response", "created_at": 1,
            "status": state["response_status"], "model": "actual-model",
            "output": [{
                "id": "msg_test", "type": "message", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": state["text"], "annotations": []}],
            }],
            "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                      "output_tokens_details": {"reasoning_tokens": 2}},
        })

    get_client = AIProjectClient.get_openai_client

    def project_client(project, **kwargs):
        return get_client(project, http_client=httpx.Client(transport=httpx.MockTransport(handle)), **kwargs)

    def model_client(**kwargs):
        return OpenAI(http_client=httpx.Client(transport=httpx.MockTransport(handle)), **kwargs)

    monkeypatch.setattr(AIProjectClient, "get_openai_client", project_client)
    monkeypatch.setattr(translation_model, "OpenAI", model_client)
    return state


def enable_agent(monkeypatch):
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://project.example.test/api/projects/test")
    monkeypatch.setenv("TRANSLATION_AGENT_NAME", "translator")
    monkeypatch.setenv("TRANSLATION_AGENT_VERSION", "7")
    monkeypatch.delenv("FOUNDRY_MODEL_ENDPOINT", raising=False)


def test_pinned_agent_uses_project_endpoint_and_preserves_contract(monkeypatch, transport):
    enable_agent(monkeypatch)
    assert config("llm").deployment_name == "test-model"

    result, usage = contextual_translation.translate(
        [{"text": "Hello"}], "en", "fr", [], "job-agent",
    )

    request, = transport["requests"]
    assert str(request.url) == "https://project.example.test/api/projects/test/openai/v1/responses"
    body = json.loads(request.content)
    assert body["agent_reference"] == {"type": "agent_reference", "name": "translator", "version": "7"}
    assert "agent" not in body
    assert "model" not in body
    assert not ({"instructions", "text", "reasoning", "tools"} & body.keys())
    assert body["store"] is False
    assert "conversation" not in body and "previous_response_id" not in body
    assert body["metadata"] == {"jobId": "job-agent"}
    assert request.headers["x-ms-client-request-id"] == "job-agent"
    assert result["segments"][0]["text"] == "Bonjour"
    assert usage["agentName"] == "translator" and usage["agentVersion"] == "7"
    assert usage["model"] == "actual-model"
    assert usage["inputTokens"] == 10 and usage["outputTokens"] == 5 and usage["reasoningTokens"] == 2


def test_direct_model_remains_available_without_agent_settings(transport):
    _, usage = translation_model.invoke_translation_model({}, "instructions", "job-direct")
    request, = transport["requests"]
    assert str(request.url) == "https://model.example.test/openai/v1/responses"
    body = json.loads(request.content)
    assert body["model"] == "test-model" and "agent_reference" not in body
    assert body["instructions"] == "instructions"
    assert body["text"]["format"]["schema"] == json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert body["text"]["format"]["strict"] is True
    assert body["reasoning"] == {"effort": "low"}
    assert "agentName" not in usage


@pytest.mark.parametrize("missing", AGENT_SETTINGS)
def test_partial_agent_configuration_fails_before_network(monkeypatch, transport, missing):
    enable_agent(monkeypatch)
    monkeypatch.delenv(missing)
    assert config("translator").engine == "translator"
    with pytest.raises(ConfigurationError, match=missing):
        config("llm")
    with pytest.raises(ConfigurationError, match=missing):
        translation_model.invoke_translation_model({}, "instructions", "job-invalid")
    assert not transport["requests"]


def test_agent_service_failure_does_not_fall_back(monkeypatch, transport):
    enable_agent(monkeypatch)
    transport["status"] = 503
    with pytest.raises(APIStatusError):
        translation_model.invoke_translation_model({}, "instructions", "job-failed")
    assert len(transport["requests"]) == 1


@pytest.mark.parametrize(("field", "value", "message"), [
    ("response_status", "incomplete", "complete response"),
    ("text", "", "complete response"),
    ("text", "not-json", "invalid JSON"),
])
def test_agent_rejects_incomplete_or_invalid_output(monkeypatch, transport, field, value, message):
    enable_agent(monkeypatch)
    transport[field] = value
    with pytest.raises(ExternalServiceError, match=message):
        translation_model.invoke_translation_model({}, "instructions", "job-invalid")


def test_publisher_sends_repository_definition_and_does_not_repin(monkeypatch, capsys):
    enable_agent(monkeypatch)
    monkeypatch.setenv("TRANSLATION_MODEL_NAME", "test-model")
    monkeypatch.setenv("TRANSLATION_REASONING_EFFORT", "medium")
    project = MagicMock()
    project.__enter__.return_value = project
    project.agents.create_version.return_value.version = "8"
    monkeypatch.setattr(publish_translation_agent, "AIProjectClient", MagicMock(return_value=project))
    monkeypatch.setattr(publish_translation_agent, "credential", Credential)

    publish_translation_agent.main()

    options = project.agents.create_version.call_args.kwargs
    assert options["agent_name"] == "translator"
    definition = options["definition"].as_dict()
    assert definition["kind"] == "prompt" and definition["model"] == "test-model"
    assert definition["instructions"] == PROMPT.read_text(encoding="utf-8")
    assert definition["tools"] == []
    assert definition["reasoning"] == {"effort": "medium"}
    assert definition["text"]["format"]["schema"] == json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert definition["text"]["format"]["strict"] is True
    assert "TRANSLATION_AGENT_VERSION=8" in capsys.readouterr().out
    assert translation_model.agent_reference()["version"] == "7"
