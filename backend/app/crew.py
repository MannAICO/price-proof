"""Lets a CrewAI team use our own Gemini client, so every call is counted in the daily limit."""
from __future__ import annotations

import os
from typing import Any

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_DISABLE_TRACKING", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

from . import config, gemini


def brain(answers: Any) -> Any:
    """`answers` is the shape the agent has to answer in."""
    from crewai import BaseLLM                                  # heavy, so only loaded when a team is asked for

    class Gemini(BaseLLM):
        answers: Any = None

        def call(self, messages, tools=None, callbacks=None, available_functions=None, from_task=None, from_agent=None,
                 response_model=None):
            if isinstance(messages, str):
                messages = [{"role": "user", "content": messages}]
            join = lambda role: "\n\n".join(str(m["content"]) for m in messages if (m["role"] == "system") == (role == "system"))
            return gemini.ask(join("user"), (), self.answers, join("system"))

        def supports_function_calling(self) -> bool:
            return False

        def supports_stop_words(self) -> bool:
            return False

    return Gemini(model=config.GEMINI_MODEL, answers=answers)
