"""The kit's face crop is the benchmark's, pixel for pixel: expected values come from the
benchmark's own crop function run on the same inputs."""

import hashlib
import io

import numpy as np
import pytest
from PIL import Image

from msie_kit.crop import CROP_SIDE, face_crop, parse_face_box

CASES = [
    ((1248, 832), (1100, 740), (0.22904, 0.20877, 0.41462, 0.487), "20888e56087d408f29c473069bad3b88f46cf1a22330c192fffa176aedeb7d6a"),
    ((832, 1248), (832, 1248), (0.4, 0.75, 0.7, 0.98), "6afe0b3d9a3be7ce2c6893cec916a39393f39db74d76b8b4490a380b210f8557"),
    ((1024, 1024), (2048, 2048), (0.1, 0.05, 0.5, 0.5), "868e332e8053df29ba58fb551ead90016a201a3160d0c862ae3db79f3b12e5b2"),
]


def test_crops_match_the_benchmark():
    rng = np.random.default_rng(7)
    for photo, output, box, expected in CASES:
        pixels = (rng.random((output[1], output[0], 3)) * 255).astype("uint8")
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "PNG")
        crop = Image.open(io.BytesIO(face_crop(buffer.getvalue(), photo, box)))
        assert crop.size == (CROP_SIDE, CROP_SIDE)
        assert hashlib.sha256(crop.convert("RGB").tobytes()).hexdigest() == expected


def test_face_box_must_lie_inside_the_image():
    assert parse_face_box("0.1,0.2,0.3,0.4") == (0.1, 0.2, 0.3, 0.4)
    with pytest.raises(ValueError):
        parse_face_box("0.5,0.2,0.3,0.4")
