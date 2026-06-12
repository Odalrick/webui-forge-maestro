import base64
import uuid
from pathlib import Path

import pytest
from PIL import Image

from webui_forge_maestro.errors import InvalidSubfolderError, LocalIOError
from webui_forge_maestro.output import (
    resolve_subfolder,
    save_generated_image,
    save_upscaled_image,
)

# Canonical 1x1 transparent PNG, base64-encoded.
ONE_PX_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgAAIAAAUAAen63NgAAAAASUVORK5CYII="
)


def test_save_generated_image_creates_dest_dir_when_missing(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "nested" / "out"
    assert not dest.exists()

    path = save_generated_image(ONE_PX_PNG_B64, info="Steps: 4", dest_dir=dest)

    assert dest.is_dir()
    assert path.name.startswith("sd_")
    assert path.name.endswith(".png")
    assert path.exists()
    assert path.parent == dest.resolve()


def test_save_generated_image_embeds_info_as_exif_image_description(
    tmp_path: Path,
) -> None:
    info = "Steps: 4, CFG: 1, Seed: 42"

    path = save_generated_image(ONE_PX_PNG_B64, info=info, dest_dir=tmp_path)

    with Image.open(path) as img:
        exif = img.getexif()
        # 0x010E is the EXIF tag id for ImageDescription
        assert exif.get(0x010E) == info


def test_save_generated_image_produces_unique_names(tmp_path: Path) -> None:
    paths = {save_generated_image(ONE_PX_PNG_B64, info="", dest_dir=tmp_path) for _ in range(5)}
    assert len(paths) == 5  # all distinct


def test_save_generated_image_uses_uuid7_so_filenames_sort_by_time(
    tmp_path: Path,
) -> None:
    # UUIDv7 puts a Unix-ms timestamp in the high bits, so successive
    # generations sort chronologically by filename.
    path = save_generated_image(ONE_PX_PNG_B64, info="", dest_dir=tmp_path)

    stem = path.name.removeprefix("sd_").removesuffix(".png")
    assert uuid.UUID(stem).version == 7


def test_save_upscaled_image_uses_upscaled_prefix(tmp_path: Path) -> None:
    path = save_upscaled_image(ONE_PX_PNG_B64, source_basename="cat.png", dest_dir=tmp_path)

    assert path.name == "upscaled_cat.png"
    assert path.parent == tmp_path.resolve()
    assert path.exists()


def test_save_upscaled_image_writes_raw_bytes_without_metadata(
    tmp_path: Path,
) -> None:
    path = save_upscaled_image(ONE_PX_PNG_B64, source_basename="cat.png", dest_dir=tmp_path)

    # Round-trip check: the decoded bytes match base64-decoded input.
    expected = base64.b64decode(ONE_PX_PNG_B64)
    assert path.read_bytes() == expected


def test_save_generated_image_raises_local_io_error_when_mkdir_fails(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "readonly"
    parent.mkdir()
    parent.chmod(0o500)  # read+execute, no write — mkdir of a child fails
    try:
        dest = parent / "out"
        with pytest.raises(LocalIOError) as exc:
            save_generated_image(ONE_PX_PNG_B64, info="x", dest_dir=dest)
        assert exc.value.operation == "mkdir"
        assert exc.value.abs_path == dest.resolve()
        assert str(exc.value).startswith(f"[local {dest.resolve()}] mkdir failed:")
    finally:
        parent.chmod(0o700)  # restore so pytest can clean up


def test_save_generated_image_raises_local_io_error_when_save_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image as PILImage

    def _broken_save(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(PILImage.Image, "save", _broken_save)

    with pytest.raises(LocalIOError) as exc:
        save_generated_image(ONE_PX_PNG_B64, info="x", dest_dir=tmp_path)
    assert exc.value.operation == "save"
    assert exc.value.abs_path.parent == tmp_path.resolve()
    assert "disk full" in str(exc.value)


def test_save_upscaled_image_raises_local_io_error_when_mkdir_fails(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "readonly"
    parent.mkdir()
    parent.chmod(0o500)
    try:
        dest = parent / "out"
        with pytest.raises(LocalIOError) as exc:
            save_upscaled_image(ONE_PX_PNG_B64, source_basename="cat.png", dest_dir=dest)
        assert exc.value.operation == "mkdir"
        assert exc.value.abs_path == dest.resolve()
    finally:
        parent.chmod(0o700)


def test_save_upscaled_image_raises_local_io_error_when_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _broken_write_bytes(self: Path, data: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", _broken_write_bytes)

    with pytest.raises(LocalIOError) as exc:
        save_upscaled_image(ONE_PX_PNG_B64, source_basename="cat.png", dest_dir=tmp_path)
    assert exc.value.operation == "write"
    assert exc.value.abs_path == (tmp_path / "upscaled_cat.png").resolve()
    assert "disk full" in str(exc.value)


def test_resolve_subfolder_returns_root_for_none(tmp_path: Path) -> None:
    assert resolve_subfolder(tmp_path, None) == tmp_path


def test_resolve_subfolder_returns_root_for_empty_string(tmp_path: Path) -> None:
    assert resolve_subfolder(tmp_path, "") == tmp_path


def test_resolve_subfolder_allows_single_segment(tmp_path: Path) -> None:
    assert resolve_subfolder(tmp_path, "flowers") == tmp_path / "flowers"


def test_resolve_subfolder_allows_nested_segments(tmp_path: Path) -> None:
    assert resolve_subfolder(tmp_path, "flowers/red") == tmp_path / "flowers" / "red"


def test_resolve_subfolder_result_stays_under_root(tmp_path: Path) -> None:
    result = resolve_subfolder(tmp_path, "flowers/red")
    assert result.is_relative_to(tmp_path)


@pytest.mark.parametrize("bad", ["cat.png", "flowers/cat.jpeg", "shot.WEBP"])
def test_resolve_subfolder_rejects_file_shaped_paths(tmp_path: Path, bad: str) -> None:
    with pytest.raises(InvalidSubfolderError) as exc:
        resolve_subfolder(tmp_path, bad)
    assert "file name" in str(exc.value)
    assert exc.value.subfolder == bad


@pytest.mark.parametrize("bad", ["Flowers", "v1.5", "../escape", "/abs", "a b", "a\\b", "flowers/"])
def test_resolve_subfolder_rejects_out_of_charset(tmp_path: Path, bad: str) -> None:
    with pytest.raises(InvalidSubfolderError) as exc:
        resolve_subfolder(tmp_path, bad)
    assert exc.value.subfolder == bad
