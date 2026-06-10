# cascade/models/fake.py
from __future__ import annotations
from cascade.models.base import Message


class FakeChatModel:
    """Deterministic scripted model for tests. Repeats last script when exhausted."""

    def __init__(self, model_id: str, scripts: list[str]):
        if not scripts:
            raise ValueError("scripts must be non-empty")
        self.model_id = model_id
        self._scripts = list(scripts)
        self._i = 0
        self.calls: list[list[Message]] = []

    def generate(self, messages: list[Message]) -> str:
        self.calls.append(list(messages))
        out = self._scripts[min(self._i, len(self._scripts) - 1)]
        self._i += 1
        return out
