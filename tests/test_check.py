import base64
import json

import pytest

from msie_kit.check import CheckFailed, EditCheck, PROMPT


class FakeClient:
    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, **request):
        self.requests.append(request)
        text = self.answers.pop(0)
        message = type("M", (), {"content": text})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


def test_request_is_the_benchmarks():
    check = EditCheck(FakeClient([]))
    request = check.request(b"A", "image/png", b"B", "image/jpeg", "Change the coat to red.")
    assert request["model"] == "gpt-6.1-sol"
    assert request["reasoning_effort"] == "medium"
    assert request["max_completion_tokens"] == 16000
    assert request["response_format"]["json_schema"]["strict"] is True
    text, before, after = request["messages"][0]["content"]
    assert text["text"] == PROMPT.format(ins="Change the coat to red.")
    assert before["image_url"] == {"url": "data:image/png;base64," + base64.b64encode(b"A").decode(), "detail": "high"}
    assert after["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_unreadable_answers_are_asked_again_then_fail():
    good = json.dumps({"verdict": "partial"})
    client = FakeClient(["nope", good])
    assert EditCheck(client)(b"A", "image/png", b"B", "image/png", "x")["verdict"] == "partial"
    assert len(client.requests) == 2
    with pytest.raises(CheckFailed):
        EditCheck(FakeClient(["{}"] * 6))(b"A", "image/png", b"B", "image/png", "x")
