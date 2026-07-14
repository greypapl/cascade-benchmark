"""ChatModel over any OpenAI-compatible endpoint: local vLLM servers, OpenAI,
OpenRouter, etc. The `openai` SDK is an optional dependency ([experiments] extra),
imported lazily so the core install and FakeChatModel tests never require it.
Inject `client` in tests to avoid both the import and any network call."""
from __future__ import annotations
from cascade.models.base import Message


class OpenAIChatModel:
    def __init__(self, model_id: str, base_url: str, api_key: str,
                 params: dict | None = None, client=None):
        self.model_id = model_id
        self.base_url = base_url
        self.api_key = api_key
        self.params = dict(params or {})
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import openai  # lazy: optional [experiments] dependency
            self._client = openai.OpenAI(base_url=self.base_url, api_key=self.api_key)
        return self._client

    def generate(self, messages: list[Message]) -> str:
        resp = self.client.chat.completions.create(
            model=self.model_id, messages=messages, **self.params)
        choices = getattr(resp, "choices", None)
        if not choices:
            raise ValueError(f"empty choices from {self.model_id}: {resp!r}")
        msg = choices[0].message
        content = msg.content
        if not content:                       # reasoning models (deepseek/OpenRouter) sometimes
            content = getattr(msg, "reasoning", None)    # put the whole reply in `reasoning`, content=None
            if not content:
                details = getattr(msg, "reasoning_details", None) or []
                content = "\n".join(
                    ((d.get("text") if isinstance(d, dict) else getattr(d, "text", None)) or "")
                    for d in details).strip() or None
        if not content:
            raise ValueError(f"null content from {self.model_id}: {resp!r}")
        return content
