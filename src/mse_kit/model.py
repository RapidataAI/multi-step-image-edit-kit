"""What the kit asks of your model: one function that edits one image as one instruction says."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from math import gcd
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class EditRequest:
    """One try of one step. `image` is the step's input exactly as the previous step returned it
    (step 1: the photo), never re-encoded; send it to your model as it is."""

    image: bytes
    content_type: str
    instruction: str
    photo_id: str
    step: int
    try_number: int
    seed: int
    photo_size: tuple[int, int]
    input_size: tuple[int, int]
    # Your `--setting` / `[settings]` values, with $aspect_ratio, $width and $height filled in.
    settings: dict[str, str] = field(default_factory=dict)

    @property
    def aspect_ratio(self) -> str:
        """The photo's shape as `3:2`, `2:3` or `1:1`, for models that take an aspect ratio."""
        return aspect_ratio(self.photo_size)


def aspect_ratio(size: tuple[int, int]) -> str:
    divisor = gcd(*size)
    return f"{size[0] // divisor}:{size[1] // divisor}"


class Refused(Exception):
    """Your model refused or rejected the request (a content filter, a 4xx answer). It uses one
    of the step's three tries. Any other exception is retried without using a try."""


@runtime_checkable
class EditModel(Protocol):
    """Return the edited image as the bytes your API returned (PNG, JPEG or WebP)."""

    def edit(self, request: EditRequest) -> bytes: ...


def edit_seed(model: str, photo_sha256: str, step: int, try_number: int) -> int:
    """The benchmark's seed rule, `int(sha256("model|photo|step|try")) mod 2^31`; use it if your
    API takes a seed, so a rerun of a try is the same draw."""
    key = f"{model}|{photo_sha256}|{step}|{try_number}"
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 2**31
