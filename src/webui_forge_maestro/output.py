"""Write base64-encoded images from Forge to PNG files on the host."""

import base64
import io
import re
import uuid
from pathlib import Path

from PIL import Image

from webui_forge_maestro.errors import InvalidSubfolderError, LocalIOError

# EXIF tag id for the ImageDescription field. Upstream stores the human-
# readable parameter string from /sdapi/v1/png-info here so opening the
# file in any EXIF-aware viewer shows the params used to generate it.
_EXIF_IMAGE_DESCRIPTION = 0x010E

# A subfolder segment ending in one of these almost certainly means the
# caller is trying to name a file; reject so they don't get a directory
# with a generated filename inside it.
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff")
# Each "/"-separated segment must be lowercase alphanumerics and hyphens.
# This also rejects absolute paths, "..", backslashes, spaces and dots.
_SEGMENT_PATTERN = re.compile(r"^[a-z0-9-]+$")


def save_generated_image(b64_image: str, info: str, dest_dir: Path) -> Path:
    """Write a generated PNG with ``info`` embedded as EXIF ImageDescription."""
    _ensure_dir(dest_dir)
    path = dest_dir / f"sd_{uuid.uuid7()}.png"
    image_bytes = base64.b64decode(_strip_data_url_prefix(b64_image))
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            exif = Image.Exif()
            exif[_EXIF_IMAGE_DESCRIPTION] = info
            img.save(path, format="PNG", exif=exif.tobytes())
    except OSError as exc:
        raise LocalIOError(path.resolve(), "save", str(exc)) from exc
    return path.resolve()


def save_upscaled_image(b64_image: str, source_basename: str, dest_dir: Path) -> Path:
    """Write an upscaled PNG next to a fixed prefix; no metadata."""
    _ensure_dir(dest_dir)
    path = dest_dir / f"upscaled_{source_basename}"
    try:
        path.write_bytes(base64.b64decode(_strip_data_url_prefix(b64_image)))
    except OSError as exc:
        raise LocalIOError(path.resolve(), "write", str(exc)) from exc
    return path.resolve()


def resolve_subfolder(root: Path, subfolder: str | None) -> Path:
    """Resolve an optional caller subfolder under the output ``root``.

    Returns ``root`` for ``None`` or ``""``. Otherwise validates ``subfolder``
    and returns ``root / subfolder``, guaranteed to stay under ``root``.
    """
    if not subfolder:
        return root
    segments = subfolder.split("/")
    if any(segment.lower().endswith(_IMAGE_SUFFIXES) for segment in segments):
        raise InvalidSubfolderError(
            subfolder,
            "that looks like a file name, not a directory — output paths are "
            "directories and the filename is generated for you",
        )
    if any(not _SEGMENT_PATTERN.match(segment) for segment in segments):
        raise InvalidSubfolderError(
            subfolder,
            "each '/'-separated segment must match [a-z0-9-] (lowercase letters, digits, hyphen)",
        )
    return root / subfolder


def _ensure_dir(dest_dir: Path) -> None:
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LocalIOError(dest_dir.resolve(), "mkdir", str(exc)) from exc


def _strip_data_url_prefix(b64: str) -> str:
    # Forge sometimes returns a data URL ("data:image/png;base64,…") and
    # sometimes the raw base64. Normalise to the latter.
    return b64.split(",", 1)[1] if "," in b64 else b64
