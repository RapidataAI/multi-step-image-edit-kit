"""The face crop people vote on, cut exactly as the benchmark cuts it for every other model."""

from __future__ import annotations

import io

from PIL import Image

CROP_SIDE = 768


def parse_face_box(text: str) -> tuple[float, float, float, float]:
    """`x0,y0,x1,y1` as fractions of the photo's width and height, as the `face_box` segment holds it."""
    x0, y0, x1, y1 = (float(part) for part in text.split(","))
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError(f"face box {text!r} is not a box inside the image")
    return x0, y0, x1, y1


def face_crop(
    image: bytes, photo_size: tuple[int, int], box: tuple[float, float, float, float]
) -> bytes:
    """The step-5 image resized to the photo's size, a square as wide as the box from its left and
    top edges (kept inside the image), at 768 px, as PNG."""
    with Image.open(io.BytesIO(image)) as opened:
        rgb = opened.convert("RGB")
    if rgb.size != photo_size:
        rgb = rgb.resize(photo_size, Image.Resampling.LANCZOS)
    width, height = photo_size
    side = round((box[2] - box[0]) * width)
    left = round(box[0] * width)
    top = min(round(box[1] * height), height - side)
    crop = rgb.crop((left, top, left + side, top + side)).resize(
        (CROP_SIDE, CROP_SIDE), Image.Resampling.LANCZOS
    )
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    return buffer.getvalue()
