"""The benchmark's edit check: OpenAI's gpt-6.1-sol, shown the step's input and output image and
its instruction, says whether the edit was made. `not_done` uses the try; `done` and `partial`
keep the image. The prompt and schema are the ones every model on the public board was checked with."""

from __future__ import annotations

import base64
import json
from importlib import resources

CHECK_MODEL = "gpt-6.1-sol"
CHECK_EFFORT = "medium"
VERDICTS = ("done", "partial", "not_done")
# An unreadable answer is asked again, this many times at most.
MAX_ASKS = 6

PROMPT = resources.files(__package__).joinpath("check_prompt.txt").read_text()
SCHEMA = json.loads(resources.files(__package__).joinpath("check_schema.json").read_text())


class CheckFailed(Exception):
    """The check gave no readable answer; the step is tried again on the next run."""


class EditCheck:
    def __init__(self, client=None, model: str = CHECK_MODEL):
        if client is None:
            from openai import OpenAI

            client = OpenAI()
        self._client = client
        self._model = model

    def request(
        self, before: bytes, before_type: str, after: bytes, after_type: str, instruction: str
    ) -> dict:
        """The chat-completions request, as the benchmark sends it."""
        return {
            "model": self._model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT.format(ins=instruction)},
                        _image_part(before, before_type),
                        _image_part(after, after_type),
                    ],
                }
            ],
            "max_completion_tokens": 16000,
            "reasoning_effort": CHECK_EFFORT,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": SCHEMA, "strict": True},
            },
        }

    def __call__(
        self, before: bytes, before_type: str, after: bytes, after_type: str, instruction: str
    ) -> dict:
        """Every field of the answer; `verdict` is one of `VERDICTS`."""
        request = self.request(before, before_type, after, after_type, instruction)
        for _ in range(MAX_ASKS):
            response = self._client.chat.completions.create(**request)
            fields = _answer(response.choices[0].message.content or "")
            if fields is not None:
                return fields
        raise CheckFailed("the edit check gave no readable answer")


def _image_part(data: bytes, content_type: str) -> dict:
    url = f"data:{content_type};base64,{base64.b64encode(data).decode()}"
    return {"type": "image_url", "image_url": {"url": url, "detail": "high"}}


def _answer(text: str) -> dict | None:
    try:
        fields = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(fields, dict) or fields.get("verdict") not in VERDICTS:
        return None
    return fields
