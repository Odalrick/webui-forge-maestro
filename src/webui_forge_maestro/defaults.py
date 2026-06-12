"""Per-model generate_image defaults — pure JSON persistence."""

import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from webui_forge_maestro.errors import LocalIOError


class ModelDefaults(BaseModel):
    """Per-model generate_image defaults. All fields optional so partial
    set/merge works. ``extra='forbid'`` rejects unknown keys as a
    ValidationError."""

    model_config = ConfigDict(extra="forbid")

    steps: int | None = None
    width: int | None = None
    height: int | None = None
    cfg_scale: float | None = None
    sampler_name: str | None = None
    scheduler_name: str | None = None
    distilled_cfg_scale: float | None = None


def load_defaults(path: Path) -> dict[str, ModelDefaults]:
    """Read all per-model defaults. Missing file -> empty dict (not an error).
    Malformed JSON or an entry with an unknown/badly-typed key surfaces as the
    underlying error (we never silently discard a hand-curated file)."""
    if not path.exists():
        return {}
    try:
        text = path.read_text()
    except OSError as exc:
        raise LocalIOError(path.resolve(), "read", str(exc)) from exc
    raw = json.loads(text)
    return {model: ModelDefaults.model_validate(value) for model, value in raw.items()}


def save_defaults(path: Path, data: dict[str, ModelDefaults]) -> None:
    """Atomically write all per-model defaults. Only set fields are persisted."""
    payload = {model: defaults.model_dump(exclude_none=True) for model, defaults in data.items()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
        os.replace(temp_path, path)
    except OSError as exc:
        raise LocalIOError(path.resolve(), "save", str(exc)) from exc


def get_model_defaults(path: Path, model: str) -> ModelDefaults | None:
    return load_defaults(path).get(model)


def set_model_defaults(path: Path, model: str, patch: ModelDefaults) -> ModelDefaults:
    """Merge ``patch`` into ``model``'s saved defaults (only set fields
    overwrite), persist, and return the merged result."""
    data = load_defaults(path)
    current = data.get(model, ModelDefaults())
    merged = current.model_copy(update=patch.model_dump(exclude_none=True))
    data[model] = merged
    save_defaults(path, data)
    return merged


def list_model_defaults(path: Path) -> dict[str, ModelDefaults]:
    return load_defaults(path)
