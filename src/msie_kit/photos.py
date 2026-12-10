"""The benchmark's photos: each one's picture, face box and five edits, read from your fork."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from msie_kit.crop import parse_face_box
from msie_kit.images import EXTENSIONS, content_type

ASSETS = "https://assets.rapidata.ai/"


@dataclass(frozen=True)
class Photo:
    photo_id: str
    source_url: str
    face_box: tuple[float, float, float, float]
    steps: tuple[str, str, str, str, str]


def from_prompt(prompt: dict) -> Photo:
    """A photo from one benchmark prompt as the API returns it."""
    segments = {segment["key"]: segment for segment in prompt.get("segments") or []}

    def text(key: str) -> str:
        segment = segments.get(key) or {}
        value = segment.get("englishText") or segment.get("originalText") or segment.get("text")
        if not value:
            raise ValueError(f"prompt {prompt['identifier']} has no {key}")
        return value

    source = (segments.get("source_image") or {}).get("asset") or {}
    if not source.get("fileName"):
        raise ValueError(f"prompt {prompt['identifier']} has no source_image")
    return Photo(
        photo_id=prompt["identifier"],
        source_url=ASSETS + source["fileName"],
        face_box=parse_face_box(text("face_box")),
        steps=tuple(text(f"step_{n}") for n in range(1, 6)),  # type: ignore[arg-type]
    )


def save(photos: list[Photo], path: Path) -> None:
    path.write_text(json.dumps([asdict(photo) for photo in photos], indent=1))


def load(path: Path) -> list[Photo]:
    if not path.exists():
        raise SystemExit(f"{path} is missing: run `msie photos` first")
    return [
        Photo(p["photo_id"], p["source_url"], tuple(p["face_box"]), tuple(p["steps"]))
        for p in json.loads(path.read_text())
    ]


def source_image(photo: Photo, cache: Path) -> tuple[bytes, str]:
    """The photo's bytes as the benchmark serves them, downloaded once."""
    for kind, extension in EXTENSIONS.items():
        cached = cache / f"{photo.photo_id}.{extension}"
        if cached.exists():
            return cached.read_bytes(), kind
    data = httpx.get(photo.source_url, follow_redirects=True, timeout=120).raise_for_status().content
    kind = content_type(data)
    if kind is None:
        raise ValueError(f"photo {photo.photo_id}: {photo.source_url} is not a readable image")
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f"{photo.photo_id}.{EXTENSIONS[kind]}").write_bytes(data)
    return data, kind
