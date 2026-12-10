"""OpenAI's image edit API, or any API that speaks it (`--setting base_url=…`), with `OPENAI_API_KEY`
(`pip install "multi-step-image-edit-kit[openai]"`)."""

from __future__ import annotations

import base64

import httpx

from msie_kit.adapters import fill
from msie_kit.images import EXTENSIONS
from msie_kit.model import EditRequest, Refused


class OpenAIImagesModel:
    """`images.edit` with the instruction as `prompt`, one image, `n` 1, and every `--setting`
    (`quality`, `size`, `output_format`, …) passed through."""

    def __init__(self, model: str, settings: dict[str, str]):
        import openai

        settings = dict(settings)
        base_url = settings.pop("base_url", None)
        self._openai = openai
        self._client = openai.OpenAI(base_url=base_url) if base_url else openai.OpenAI()
        self.model = model
        self.settings = settings

    def edit(self, request: EditRequest) -> bytes:
        name = f"input.{EXTENSIONS[request.content_type]}"
        extra = fill(self.settings, request.aspect_ratio, request.input_size)
        try:
            result = self._client.images.edit(
                model=self.model,
                image=(name, request.image, request.content_type),
                prompt=request.instruction,
                n=1,
                **extra,
            )
        except self._openai.BadRequestError as error:
            raise Refused(str(error)[:300]) from error
        item = result.data[0]
        if item.b64_json:
            return base64.b64decode(item.b64_json)
        if item.url:
            return httpx.get(item.url, timeout=120, follow_redirects=True).raise_for_status().content
        raise Refused("no image in the answer")
