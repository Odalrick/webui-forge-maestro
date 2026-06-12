import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from webui_forge_maestro.defaults import (
    ModelDefaults,
    load_defaults,
    save_defaults,
)

# ---------------------------------------------------------------------------
# Stage 1 — ModelDefaults model + load/save round-trip
# ---------------------------------------------------------------------------


def test_load_defaults_returns_empty_dict_when_file_missing(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    assert load_defaults(path) == {}


def test_load_save_round_trips_data(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    original = {"flux1-dev": ModelDefaults(steps=20, cfg_scale=1.0)}
    save_defaults(path, original)

    loaded = load_defaults(path)

    assert loaded == original


def test_model_defaults_forbids_extra_keys() -> None:
    with pytest.raises(ValidationError):
        ModelDefaults.model_validate({"steps": 20, "bogus": 1})


def test_save_defaults_excludes_none_fields_from_json(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    save_defaults(path, {"flux1-dev": ModelDefaults(steps=30)})

    raw = json.loads(path.read_text())

    assert raw == {"flux1-dev": {"steps": 30}}
