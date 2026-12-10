"""Ready-made models: `fal:<endpoint>`, `openai:<model>`, `http:<url>`, or your own
`path/to/file.py:object` (or `package.module:object`)."""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

from mse_kit.model import EditModel


def load_model(spec: str, settings: dict[str, str]) -> EditModel:
    kind, _, target = spec.partition(":")
    if kind == "fal":
        from mse_kit.adapters.fal import FalModel

        return FalModel(target, settings)
    if kind == "openai":
        from mse_kit.adapters.openai_images import OpenAIImagesModel

        return OpenAIImagesModel(target, settings)
    if kind in ("http", "https"):
        from mse_kit.adapters.http import HttpModel

        return HttpModel(spec, settings)
    module_name, _, attribute = spec.rpartition(":")
    if not module_name:
        raise SystemExit(f"--model {spec!r}: use fal:<endpoint>, openai:<model>, http(s)://… or file.py:object")
    if module_name.endswith(".py"):
        path = Path(module_name).resolve()
        loaded = importlib.util.spec_from_file_location(path.stem, path)
        if loaded is None or loaded.loader is None:
            raise SystemExit(f"cannot load {path}")
        module = importlib.util.module_from_spec(loaded)
        loaded.loader.exec_module(module)
    else:
        module = importlib.import_module(module_name)
    model = getattr(module, attribute)
    if isinstance(model, type):
        model = model(**settings) if settings else model()
    if not hasattr(model, "edit"):
        raise SystemExit(f"{spec} has no edit(request) method")
    return model


def fill(settings: dict[str, str], aspect_ratio: str, size: tuple[int, int]) -> dict[str, str]:
    """`$aspect_ratio`, `$width` and `$height` in a setting replaced by the photo's ratio and the
    step input's size, as the benchmark's own settings write them."""
    return {
        key: value.replace("$aspect_ratio", aspect_ratio)
        .replace("$width", str(size[0]))
        .replace("$height", str(size[1]))
        for key, value in settings.items()
    }
