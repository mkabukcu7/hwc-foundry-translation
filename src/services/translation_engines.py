# SPDX-License-Identifier: MIT
import os
from dataclasses import dataclass
from math import isfinite

from agents.translation import reasoning_effort
from services.config import ConfigurationError, required

ENGINES = ("translator", "llm")


@dataclass(frozen=True)
class EngineConfig:
    engine: str
    model_name: str
    deployment_name: str | None = None
    reasoning_effort: str | None = None


def agent_reference():
    names = ("FOUNDRY_PROJECT_ENDPOINT", "TRANSLATION_AGENT_NAME", "TRANSLATION_AGENT_VERSION")
    if not any(os.getenv(name, "").strip() for name in names):
        return None
    for name in names:
        required(name)
    return {
        "type": "agent_reference",
        "name": required("TRANSLATION_AGENT_NAME"),
        "version": required("TRANSLATION_AGENT_VERSION"),
    }


def config(engine="translator"):
    if engine == "translator":
        return EngineConfig(engine, "Azure Translator NMT")
    if engine != "llm":
        raise ConfigurationError("Engine must be translator or llm")
    deployment = required("TRANSLATION_MODEL_NAME")
    if agent_reference() is None:
        required("FOUNDRY_MODEL_ENDPOINT")
    return EngineConfig(engine, deployment, deployment, reasoning_effort())


def _rate(name):
    value = os.getenv(name, "").strip()
    if not value:
        return None
    try:
        rate = float(value)
    except ValueError:
        raise ConfigurationError(f"{name} must be a finite nonnegative number") from None
    if not isfinite(rate) or rate < 0:
        raise ConfigurationError(f"{name} must be a finite nonnegative number")
    return rate


def estimate_cost(engine, *, input_tokens=None, output_tokens=None, characters=None):
    if engine.engine == "translator":
        rate = _rate("TRANSLATOR_CHARACTER_RATE")
        return characters * rate / 1_000_000 if rate is not None and characters is not None else None
    input_rate, output_rate = _rate("LLM_INPUT_RATE"), _rate("LLM_OUTPUT_RATE")
    if any(value is None for value in (input_rate, output_rate, input_tokens, output_tokens)):
        return None
    return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
