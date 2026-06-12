import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from webui_forge_maestro.defaults import (
    ModelDefaults,
    get_model_defaults,
    list_model_defaults,
    load_defaults,
    save_defaults,
    set_model_defaults,
)
from webui_forge_maestro.errors import LocalIOError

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


# ---------------------------------------------------------------------------
# Stage 2 — get/set/list with per-field merge
# ---------------------------------------------------------------------------


def test_set_model_defaults_merges_subsequent_patches(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    set_model_defaults(path, "m", ModelDefaults(steps=20))
    set_model_defaults(path, "m", ModelDefaults(cfg_scale=1.0))

    result = get_model_defaults(path, "m")

    assert result is not None
    assert result.steps == 20
    assert result.cfg_scale == 1.0


def test_set_model_defaults_returns_merged_result(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    set_model_defaults(path, "m", ModelDefaults(steps=20))

    result = set_model_defaults(path, "m", ModelDefaults(cfg_scale=1.0))

    assert result.steps == 20
    assert result.cfg_scale == 1.0


def test_get_model_defaults_returns_none_for_unknown_model(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    assert get_model_defaults(path, "unknown") is None


def test_list_model_defaults_returns_all_saved_models(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    save_defaults(
        path,
        {
            "model-a": ModelDefaults(steps=10),
            "model-b": ModelDefaults(width=512),
        },
    )

    result = list_model_defaults(path)

    assert set(result.keys()) == {"model-a", "model-b"}
    assert result["model-a"].steps == 10
    assert result["model-b"].width == 512


# ---------------------------------------------------------------------------
# Stage 3 — atomic write + LocalIOError
# ---------------------------------------------------------------------------


def test_save_defaults_raises_local_io_error_on_readonly_parent(tmp_path: Path) -> None:
    parent = tmp_path / "readonly"
    parent.mkdir()
    parent.chmod(0o500)  # read+execute, no write — mkdir of child fails
    try:
        path = parent / "sub" / "defaults.json"
        with pytest.raises(LocalIOError) as exc:
            save_defaults(path, {"m": ModelDefaults(steps=1)})
        assert exc.value.operation == "save"
        assert exc.value.abs_path == path.resolve()
        assert str(exc.value).startswith(f"[local {path.resolve()}] save failed:")
    finally:
        parent.chmod(0o700)  # restore so pytest can clean up tmp_path


def test_load_defaults_raises_local_io_error_on_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    path.write_text("{not valid json")
    with pytest.raises(LocalIOError) as exc:
        load_defaults(path)
    assert exc.value.operation == "parse"


def test_load_defaults_raises_local_io_error_on_unknown_key(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    path.write_text(json.dumps({"flux1-dev": {"bogus": 1}}))
    with pytest.raises(LocalIOError) as exc:
        load_defaults(path)
    assert exc.value.operation == "parse"


def test_load_defaults_raises_local_io_error_on_non_object_json(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    path.write_text("[]")
    with pytest.raises(LocalIOError) as exc:
        load_defaults(path)
    assert exc.value.operation == "parse"


def test_save_defaults_leaves_no_tmp_file_on_success(tmp_path: Path) -> None:
    path = tmp_path / "defaults.json"
    save_defaults(path, {"m": ModelDefaults(steps=5)})

    tmp_file = path.with_suffix(path.suffix + ".tmp")
    assert not tmp_file.exists()
