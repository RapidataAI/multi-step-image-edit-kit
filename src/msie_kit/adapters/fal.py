"""Any image-edit endpoint on fal.ai (`pip install "multi-step-image-edit-kit[fal]"`, `FAL_KEY`)."""

from __future__ import annotations

import json

import httpx

from msie_kit.adapters import fill
from msie_kit.model import EditRequest, Refused

# Fields the kit sets itself; a --setting for one of them is refused.
RESERVED = ("prompt", "image_urls", "image_url", "seed", "num_images")


class FalModel:
    """Sends the instruction as `prompt`, the image as `image_urls` (or `image_url` with
    `--setting image_field=image_url`), `num_images` 1, the benchmark's seed, and every
    `--setting`; values that parse as JSON (numbers, true/false, objects) are sent as such."""

    def __init__(self, endpoint: str, settings: dict[str, str]):
        import fal_client

        self._fal = fal_client
        self.endpoint = endpoint
        settings = dict(settings)
        self._image_field = settings.pop("image_field", "image_urls")
        self._send_seed = settings.pop("send_seed", "true").lower() == "true"
        clash = sorted(set(settings) & set(RESERVED))
        if clash:
            raise SystemExit(f"--setting {clash[0]} is set by the kit")
        self.settings = settings

    def edit(self, request: EditRequest) -> bytes:
        url = self._fal.upload(request.image, request.content_type)
        arguments: dict[str, object] = {"prompt": request.instruction, "num_images": 1}
        arguments[self._image_field] = [url] if self._image_field == "image_urls" else url
        if self._send_seed:
            arguments["seed"] = request.seed
        for key, value in fill(self.settings, request.aspect_ratio, request.input_size).items():
            arguments[key] = _typed(value)
        try:
            result = self._fal.subscribe(self.endpoint, arguments=arguments)
        except Exception as error:
            status = getattr(getattr(error, "response", None), "status_code", None) or getattr(error, "status_code", None)
            if status is not None and 400 <= status < 500 and status != 429:
                raise Refused(str(error)[:300]) from error
            raise
        images = result.get("images") or ([result["image"]] if result.get("image") else [])
        if not images:
            raise Refused(f"no image in the answer: {json.dumps(result)[:300]}")
        return httpx.get(images[0]["url"], timeout=120, follow_redirects=True).raise_for_status().content


def _typed(value: str) -> object:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value
