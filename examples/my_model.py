"""A model of your own: `msie generate --model examples/my_model.py:MyModel --name "My Model 1.0"`,
or with `--config examples/config.toml`.

Replace the body of `edit` with a call to your API. Send `request.image` as it is (the previous
step's output, never re-encoded), and return the image bytes your API returned. Your settings
(`--setting key=value` or the config file's `[settings]`) arrive in `request.settings`."""

import os

import httpx

from msie_kit.model import EditRequest, Refused


class MyModel:
    def __init__(self):
        self.url = os.environ.get("MY_MODEL_URL", "https://example.com/v1/edit")
        self.api_key = os.environ.get("MY_MODEL_API_KEY", "")

    def edit(self, request: EditRequest) -> bytes:
        response = httpx.post(
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            files={"image": ("input", request.image, request.content_type)},
            data={"prompt": request.instruction, "seed": str(request.seed), **request.settings},
            timeout=600,
        )
        if response.status_code in (400, 403, 422):
            # A content filter or a rejected request: uses one of the step's three tries.
            raise Refused(response.text[:300])
        response.raise_for_status()
        return response.content
