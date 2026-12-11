"""One photo's chain, made as the benchmark makes it: five steps in order, each editing the
previous step's output, up to three tries per step. With the edit check, the first output it
accepts is kept and three rejected tries stop the chain for good; without it, the first image
returned is kept. Every try is written to disk at once, so a stopped run continues where it was."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from msie_kit.adapters import fill
from msie_kit.crop import face_crop
from msie_kit.images import EXTENSIONS, content_type, size_of
from msie_kit.model import EditModel, EditRequest, Refused, aspect_ratio, edit_seed
from msie_kit.photos import Photo

MAX_TRIES = 3
# Wider than this, the face crop (cut on the photo's own shape) is visibly stretched.
SHAPE_TOLERANCE = 0.02
# A failure that is not a refusal (a timeout, a 5xx, a dropped connection) is sent again this
# many times, waiting 2, 4, 8… seconds; it never uses a try.
RETRIES = 5

Check = Callable[[bytes, str, bytes, str, str], dict]


@dataclass
class Chain:
    """The chain's record, `chain.json` in its photo's folder."""

    folder: Path
    record: dict

    @property
    def status(self) -> str:
        return self.record["status"]

    def save(self) -> None:
        path = self.folder / "chain.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.record, indent=1))
        temporary.replace(path)

    def image(self, name: str) -> tuple[bytes, str]:
        data = (self.folder / name).read_bytes()
        kind = content_type(data)
        if kind is None:
            raise ValueError(f"{self.folder / name} is not a readable image")
        return data, kind


def open_chain(folder: Path, photo: Photo, model_name: str, edit_check: bool) -> Chain:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "chain.json"
    if path.exists():
        chain = Chain(folder, json.loads(path.read_text()))
        if chain.record["editCheck"] != edit_check:
            raise SystemExit(
                f"{folder} was made with the edit check {'on' if chain.record['editCheck'] else 'off'}; "
                "use the same setting or a new output folder"
            )
        return chain
    chain = Chain(
        folder,
        {
            "photoId": photo.photo_id,
            "model": model_name,
            "editCheck": edit_check,
            "status": "editing",
            "stoppedAtStep": None,
            "steps": [],
        },
    )
    chain.save()
    return chain


def make_chain(
    photo: Photo,
    source: tuple[bytes, str],
    model: EditModel,
    model_name: str,
    check: Check | None,
    folder: Path,
    log: Callable[[str], None] = print,
    settings: dict[str, str] | None = None,
) -> Chain:
    """The photo's chain, finished or stopped, with its face crop once finished."""
    chain = open_chain(folder, photo, model_name, check is not None)
    if chain.status != "editing":
        return chain
    photo_size = size_of(source[0])
    photo_sha = hashlib.sha256(source[0]).hexdigest()
    before = source
    for number, instruction in enumerate(photo.steps, start=1):
        step = _step(chain, number, instruction)
        if step["acceptedTry"] is None:
            kept = _edit_step(chain, step, before, model, model_name, check, photo, photo_size, photo_sha, log, settings or {})
            if kept is None:
                chain.record["status"] = "stopped"
                chain.record["stoppedAtStep"] = number
                chain.save()
                log(f"{photo.photo_id}: stopped at step {number}")
                return chain
        accepted = next(t for t in step["tries"] if t["try"] == step["acceptedTry"])
        before = chain.image(accepted["image"])
    crop = face_crop(before[0], photo_size, photo.face_box)
    (folder / "crop.png").write_bytes(crop)
    chain.record["status"] = "finished"
    chain.save()
    log(f"{photo.photo_id}: finished")
    return chain


def _step(chain: Chain, number: int, instruction: str) -> dict:
    for step in chain.record["steps"]:
        if step["step"] == number:
            return step
    step = {"step": number, "instruction": instruction, "acceptedTry": None, "tries": []}
    chain.record["steps"].append(step)
    chain.save()
    return step


def _edit_step(
    chain: Chain,
    step: dict,
    before: tuple[bytes, str],
    model: EditModel,
    model_name: str,
    check: Check | None,
    photo: Photo,
    photo_size: tuple[int, int],
    photo_sha: str,
    log: Callable[[str], None],
    settings: dict[str, str],
) -> dict | None:
    """The accepted try, or None when all three are used up."""
    for number in range(1, MAX_TRIES + 1):
        tried = next((t for t in step["tries"] if t["try"] == number), None)
        if tried is None:
            input_size = size_of(before[0])
            request = EditRequest(
                image=before[0],
                content_type=before[1],
                instruction=step["instruction"],
                photo_id=photo.photo_id,
                step=step["step"],
                try_number=number,
                seed=edit_seed(model_name, photo_sha, step["step"], number),
                photo_size=photo_size,
                input_size=input_size,
                settings=fill(settings, aspect_ratio(photo_size), input_size),
            )
            tried = _try(chain, step, request, model)
        if tried["image"] is None:
            log(f"{photo.photo_id} step {step['step']} try {number}: {tried['error']}")
            continue
        if check is not None and tried["check"] is None:
            after = chain.image(tried["image"])
            tried["check"] = check(before[0], before[1], after[0], after[1], step["instruction"])
            chain.save()
        if tried["check"] is None or tried["check"]["verdict"] != "not_done":
            step["acceptedTry"] = number
            chain.save()
            width, height = size_of(chain.image(tried["image"])[0])
            if abs((width / height) / (photo_size[0] / photo_size[1]) - 1) > SHAPE_TOLERANCE:
                log(
                    f"{photo.photo_id} step {step['step']}: your model returned {width}×{height} for a "
                    f"{aspect_ratio(photo_size)} photo; the face crop will be stretched. Pass the photo's "
                    "shape to your model ($aspect_ratio, or $width and $height)."
                )
            return tried
        log(f"{photo.photo_id} step {step['step']} try {number}: check says not done")
    return None


def _try(chain: Chain, step: dict, request: EditRequest, model: EditModel) -> dict:
    """One call of the model, written down at once; a refusal or an unreadable image uses the try."""
    started = time.monotonic()
    tried = {
        "try": request.try_number,
        "seed": request.seed,
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "image": None,
        "error": None,
        "check": None,
        "seconds": None,
    }
    for attempt in range(RETRIES + 1):
        try:
            data = model.edit(request)
            break
        except Refused as refusal:
            tried["error"] = f"refused: {refusal}"
            data = None
            break
        except Exception:
            if attempt == RETRIES:
                raise
            time.sleep(2 ** (attempt + 1))
    if data is not None:
        kind = content_type(data)
        if kind is None:
            tried["error"] = "no readable image in the answer"
        else:
            name = f"step{request.step}_try{request.try_number}.{EXTENSIONS[kind]}"
            (chain.folder / name).write_bytes(data)
            tried["image"] = name
    tried["seconds"] = round(time.monotonic() - started, 3)
    step["tries"].append(tried)
    chain.save()
    return tried
