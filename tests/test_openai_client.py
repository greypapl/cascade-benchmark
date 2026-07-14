import pytest
from cascade.models.base import ChatModel
from cascade.models.openai_client import OpenAIChatModel


class _Msg:
    def __init__(self, content): self.content = content

class _Choice:
    def __init__(self, content): self.message = _Msg(content)

class _Resp:
    def __init__(self, choices): self.choices = choices

class _Completions:
    def __init__(self, resp): self._resp = resp; self.calls = []
    def create(self, **kwargs): self.calls.append(kwargs); return self._resp

class _Client:
    def __init__(self, resp): self.chat = type("C", (), {"completions": _Completions(resp)})()


def test_satisfies_chatmodel_protocol():
    m = OpenAIChatModel("m", "http://x/v1", "k", client=_Client(_Resp([_Choice("hi")])))
    assert isinstance(m, ChatModel)
    assert m.model_id == "m"


def test_generate_returns_content_and_forwards_params():
    client = _Client(_Resp([_Choice("the reply")]))
    m = OpenAIChatModel("qwen", "http://x/v1", "k",
                        params={"temperature": 0.7, "seed": 3}, client=client)
    out = m.generate([{"role": "user", "content": "hello"}])
    assert out == "the reply"
    call = client.chat.completions.calls[0]
    assert call["model"] == "qwen" and call["temperature"] == 0.7 and call["seed"] == 3
    assert call["messages"][0]["content"] == "hello"


def test_generate_raises_on_empty_choices():
    m = OpenAIChatModel("m", "http://x/v1", "k", client=_Client(_Resp([])))
    with pytest.raises(ValueError, match=r"empty choices"):
        m.generate([{"role": "user", "content": "x"}])


def test_generate_raises_on_null_content():
    m = OpenAIChatModel("m", "http://x/v1", "k", client=_Client(_Resp([_Choice(None)])))
    with pytest.raises(ValueError, match=r"null content"):
        m.generate([{"role": "user", "content": "x"}])


class _MsgR:
    def __init__(self, content, reasoning=None, reasoning_details=None):
        self.content = content
        self.reasoning = reasoning
        self.reasoning_details = reasoning_details

class _ChoiceR:
    def __init__(self, msg): self.message = msg


def test_generate_falls_back_to_reasoning_when_content_null():
    msg = _MsgR(None, reasoning="the actual reply")     # deepseek/OpenRouter reasoning model
    m = OpenAIChatModel("ds", "http://x/v1", "k", client=_Client(_Resp([_ChoiceR(msg)])))
    assert m.generate([{"role": "user", "content": "x"}]) == "the actual reply"


def test_generate_falls_back_to_reasoning_details_when_no_reasoning():
    msg = _MsgR(None, reasoning=None,
                reasoning_details=[{"type": "reasoning.text", "text": "from details"}])
    m = OpenAIChatModel("ds", "http://x/v1", "k", client=_Client(_Resp([_ChoiceR(msg)])))
    assert m.generate([{"role": "user", "content": "x"}]) == "from details"
