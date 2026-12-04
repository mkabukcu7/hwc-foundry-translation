# SPDX-License-Identifier: MIT
import json
from contextlib import ExitStack
from time import perf_counter

from azure.ai.projects import AIProjectClient
from azure.identity import get_bearer_token_provider
from openai import NOT_GIVEN, OpenAI

from agents.translation import SCHEMA
from agents.translation import reasoning_effort as configured_reasoning_effort
from services.config import ExternalServiceError, credential, integer, required
from services.translation_engines import agent_reference


def invoke_translation_model(data, instructions, job_id, *, model=None, reasoning_effort=None):
    model = model or required("TRANSLATION_MODEL_NAME")
    effort = reasoning_effort or configured_reasoning_effort()
    agent = agent_reference()
    started = perf_counter()
    with ExitStack() as stack:
        if agent:
            project = stack.enter_context(AIProjectClient(
                endpoint=required("FOUNDRY_PROJECT_ENDPOINT"), credential=credential(),
            ))
            client = stack.enter_context(project.get_openai_client(
                timeout=integer("TRANSLATION_TIMEOUT_SECONDS", 180), max_retries=0,
            ))
        else:
            client = stack.enter_context(OpenAI(
                base_url=required("FOUNDRY_MODEL_ENDPOINT"),
                api_key=get_bearer_token_provider(credential(), "https://ai.azure.com/.default"),
                timeout=integer("TRANSLATION_TIMEOUT_SECONDS", 180),
                max_retries=0,
            ))
        response = client.responses.create(
            model=NOT_GIVEN if agent else model,
            extra_body={"agent_reference": agent} if agent else None,
            instructions=NOT_GIVEN if agent else instructions,
            input=json.dumps(data, ensure_ascii=False),
            reasoning=NOT_GIVEN if agent else {"effort": effort},
            text=NOT_GIVEN if agent else {
                "format": {"type": "json_schema", "name": "translation",
                           "schema": json.loads(SCHEMA.read_text(encoding="utf-8")), "strict": True},
            },
            max_output_tokens=integer("TRANSLATION_MAX_OUTPUT_TOKENS", 8192),
            metadata={"jobId": job_id},
            extra_headers={"x-ms-client-request-id": job_id},
            store=False,
        )
    if response.status != "completed" or not response.output_text:
        raise ExternalServiceError(f"Translation model did not return a complete response; jobId={job_id}")
    try:
        result = json.loads(response.output_text)
    except ValueError:
        raise ExternalServiceError(f"Translation model returned invalid JSON; jobId={job_id}") from None
    usage = response.usage
    details = usage.output_tokens_details if usage else None
    return result, {
        "model": response.model if agent else model,
        "responseModel": response.model,
        **({"agentName": agent["name"], "agentVersion": agent["version"]} if agent else {}),
        "inputTokens": usage.input_tokens if usage else None,
        "outputTokens": usage.output_tokens if usage else None,
        "reasoningTokens": details.reasoning_tokens if details else None,
        "durationSeconds": perf_counter() - started,
    }
