"""Your own HTTP endpoint: the kit POSTs a multipart form with `image` (the file), `instruction`
and `seed`, plus every `--setting` as a form field, and expects the edited image as the body.
A 4xx answer (other than 429) counts as a refusal; `--setting header.Authorization="Bearer …"`
sends a header instead of a field."""

from __future__ import annotations

import httpx

from msie_kit.adapters import fill
from msie_kit.images import EXTENSIONS
from msie_kit.model import EditRequest, Refused


class HttpModel:
    def __init__(self, url: str, settings: dict[str, str]):
        self.url = url
        self.headers = {k.removeprefix("header."): v for k, v in settings.items() if k.startswith("header.")}
        self.settings = {k: v for k, v in settings.items() if not k.startswith("header.")}
        self._client = httpx.Client(timeout=600)

    def edit(self, request: EditRequest) -> bytes:
        fields = {"instruction": request.instruction, "seed": str(request.seed)}
        fields |= fill(self.settings, request.aspect_ratio, request.input_size)
        name = f"input.{EXTENSIONS[request.content_type]}"
        response = self._client.post(
            self.url,
            data=fields,
            files={"image": (name, request.image, request.content_type)},
            headers=self.headers,
        )
        if 400 <= response.status_code < 500 and response.status_code != 429:
            raise Refused(f"{response.status_code}: {response.text[:300]}")
        response.raise_for_status()
        return response.content
