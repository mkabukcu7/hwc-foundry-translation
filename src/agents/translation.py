# SPDX-License-Identifier: MIT
"""Reproducible Foundry prompt-agent definition for document translation."""

import json
import os
from pathlib import Path

from azure.ai.projects.models import (
    PromptAgentDefinition,
    PromptAgentDefinitionTextOptions,
    Reasoning,
    TextResponseFormatJsonSchema,
)

from services.config import ConfigurationError, required

ROOT = Path(__file__).resolve().parents[1]
PROMPT = ROOT / "prompts" / "contextual_translation.md"
SCHEMA = ROOT / "schemas" / "contextual_translation.schema.json"


def reasoning_effort():
    effort = os.getenv("TRANSLATION_REASONING_EFFORT", "").strip() or "low"
    if effort not in {"none", "low", "medium", "high"}:
        raise ConfigurationError("TRANSLATION_REASONING_EFFORT must be none, low, medium, or high")
    return effort


def definition():
    return PromptAgentDefinition(
        model=required("TRANSLATION_MODEL_NAME"),
        instructions=PROMPT.read_text(encoding="utf-8"),
        reasoning=Reasoning(effort=reasoning_effort()),
        tools=[],
        text=PromptAgentDefinitionTextOptions(
            format=TextResponseFormatJsonSchema(
                name="translation",
                schema=json.loads(SCHEMA.read_text(encoding="utf-8")),
                strict=True,
            ),
        ),
    )
