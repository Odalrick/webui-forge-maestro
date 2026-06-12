"""Per-model generate_image defaults — pure JSON persistence."""

import json
import os
from pathlib import Path
from typing import cast

from pydantic import BaseModel, ConfigDict, ValidationError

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
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LocalIOError(path.resolve(), "parse", str(exc)) from exc
    if not isinstance(raw, dict):
        raise LocalIOError(
            path.resolve(), "parse", f"expected a JSON object, got {type(raw).__name__}"
        )
    raw_dict = cast("dict[str, object]", raw)
    try:
        return {model: ModelDefaults.model_validate(value) for model, value in raw_dict.items()}
    except ValidationError as exc:
        raise LocalIOError(path.resolve(), "parse", str(exc)) from exc


def save_defaults(path: Path, data: dict[str, ModelDefaults]) -> None:
    """Atomically write all per-model defaults. Only set fields are persisted.
    Creates parent directories if needed."""
    payload = {model: defaults.model_dump(exclude_none=True) for model, defaults in data.items()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
        os.replace(temp_path, path)
    except OSError as exc:
        raise LocalIOError(path.resolve(), "save", str(exc)) from exc


def get_model_defaults(path: Path, model: str) -> ModelDefaults | None:
    """Return saved defaults for ``model``, or ``None`` if none exist."""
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
    """Return saved defaults for every model.

    Alias of ``load_defaults`` for naming symmetry with the tool layer."""
    return load_defaults(path)
