"""A model of your own: `mse generate --model examples/my_model.py:MyModel --name "My Model 1.0"`.

Replace the body of `edit` with a call to your API. Send `request.image` as it is (the previous
step's output, never re-encoded), and return the image bytes your API returned."""

import httpx

from mse_kit.model import EditRequest, Refused


class MyModel:
    def __init__(self, url: str = "https://example.com/v1/edit", api_key: str = ""):
        self.url = url
        self.api_key = api_key

    def edit(self, request: EditRequest) -> bytes:
        response = httpx.post(
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            files={"image": ("input", request.image, request.content_type)},
            data={
                "prompt": request.instruction,
                "seed": str(request.seed),
                "aspect_ratio": request.aspect_ratio,
            },
            timeout=600,
        )
        if response.status_code in (400, 403, 422):
            # A content filter or a rejected request: uses one of the step's three tries.
            raise Refused(response.text[:300])
        response.raise_for_status()
        return response.content
