# Output Subfolders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the free-form `output_path` tool parameter with an optional, validated `subfolder` under the configured output root, so files always land in one scratch area, sorted into folders, with auto-generated uuid7 names.

**Architecture:** A new `resolve_subfolder(root, subfolder)` helper in `output.py` validates the caller's subfolder (file-shaped reject, then charset reject) and returns the destination directory under the configured root. Both tool methods call it *before* any Forge request, so a bad subfolder fails fast. Bad input raises a new `InvalidSubfolderError`, a third sibling under `MaestroError` alongside `ForgeError` and `LocalIOError`.

**Tech Stack:** Python 3.14, pydantic, FastMCP, pytest (`*_test.py` alongside source), ruff, pyright (strict on `src/`).

**Spec:** `docs/superpowers/specs/2026-06-12-output-subfolders-design.md`

---

## File Structure

- `src/webui_forge_maestro/errors.py` — add `InvalidSubfolderError`; update module docstring (third branch).
- `src/webui_forge_maestro/errors_test.py` — add hierarchy + message-format tests.
- `src/webui_forge_maestro/output.py` — add `resolve_subfolder` + module-level suffix/charset constants.
- `src/webui_forge_maestro/output_test.py` — add `resolve_subfolder` unit tests.
- `src/webui_forge_maestro/server.py` — swap `output_path` → `subfolder` in both tools; resolve dest dir up-front via `resolve_subfolder`.
- `src/webui_forge_maestro/server_test.py` — replace the `output_path` test; add subfolder-routing + fail-fast tests for both tools.
- `README.md` — new "Output directory" section; update tool bullets.
- `BACKLOG.md` — remove the implemented "Output management" items and the temp-artefact Workflow bullet.
- `CLAUDE.md` — extend the `output.py` architecture line.

---

## Task 1: `InvalidSubfolderError` exception

**Files:**
- Modify: `src/webui_forge_maestro/errors.py`
- Test: `src/webui_forge_maestro/errors_test.py`

- [ ] **Step 1: Write the failing tests**

Add to `src/webui_forge_maestro/errors_test.py`. Add `InvalidSubfolderError` to the existing import block from `webui_forge_maestro.errors`, then append:

```python
def test_invalid_subfolder_error_descends_from_maestro_error_but_not_forge_error() -> None:
    assert issubclass(InvalidSubfolderError, MaestroError)
    assert not issubclass(InvalidSubfolderError, ForgeError)


def test_invalid_subfolder_error_message_format() -> None:
    err = InvalidSubfolderError("cat.png", "that looks like a file name")
    assert str(err) == "[output] invalid subfolder 'cat.png': that looks like a file name"
    assert err.subfolder == "cat.png"
    assert err.reason == "that looks like a file name"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/webui_forge_maestro/errors_test.py -v`
Expected: FAIL — `ImportError: cannot import name 'InvalidSubfolderError'`.

- [ ] **Step 3: Implement the exception**

In `src/webui_forge_maestro/errors.py`, update the module docstring's opening so the third branch is documented. Replace:

```python
"""Exception taxonomy for webui-forge-maestro.

Two trunks under ``MaestroError`` make it unambiguous which machine to look
at when something fails:

* ``ForgeError`` and its subclasses — the failure happened on the Forge
  host (HTTP transport, HTTP response, or empty/malformed payload).
* ``LocalIOError`` — the failure happened on the MCP host's filesystem.

Each constructor formats a tagged message so the side is visible even if
only the message string survives downstream.
"""
```

with:

```python
"""Exception taxonomy for webui-forge-maestro.

Branches under ``MaestroError`` make it unambiguous what failed:

* ``ForgeError`` and its subclasses — the failure happened on the Forge
  host (HTTP transport, HTTP response, or empty/malformed payload).
* ``LocalIOError`` — the failure happened on the MCP host's filesystem.
* ``InvalidSubfolderError`` — the caller passed an unusable output
  subfolder; raised before any Forge call.

Each constructor formats a tagged message so the source is visible even if
only the message string survives downstream.
"""
```

Then append this class to the end of the file:

```python
class InvalidSubfolderError(MaestroError):
    """Caller passed a subfolder that isn't a safe relative directory name."""

    def __init__(self, subfolder: str, reason: str) -> None:
        super().__init__(f"[output] invalid subfolder {subfolder!r}: {reason}")
        self.subfolder = subfolder
        self.reason = reason
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest src/webui_forge_maestro/errors_test.py -v`
Expected: PASS (all errors tests, including the two new ones).

- [ ] **Step 5: Commit**

```bash
git add src/webui_forge_maestro/errors.py src/webui_forge_maestro/errors_test.py
git commit -m "errors: add InvalidSubfolderError for bad output subfolders"
```

---

## Task 2: `resolve_subfolder` helper

**Files:**
- Modify: `src/webui_forge_maestro/output.py`
- Test: `src/webui_forge_maestro/output_test.py`

- [ ] **Step 1: Write the failing tests**

In `src/webui_forge_maestro/output_test.py`, extend the import from `webui_forge_maestro.output` to also import `resolve_subfolder`, and add `from webui_forge_maestro.errors import InvalidSubfolderError` (next to the existing `LocalIOError` import — keep them on one import statement). Append:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/webui_forge_maestro/output_test.py -v`
Expected: FAIL — `ImportError: cannot import name 'resolve_subfolder'`.

- [ ] **Step 3: Implement the helper**

In `src/webui_forge_maestro/output.py`, add `import re` to the imports (after `import io`), extend the errors import to `from webui_forge_maestro.errors import InvalidSubfolderError, LocalIOError`, and add module-level constants below `_EXIF_IMAGE_DESCRIPTION`:

```python
# A subfolder segment ending in one of these almost certainly means the
# caller is trying to name a file; reject so they don't get a directory
# with a generated filename inside it.
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff")
# Each "/"-separated segment must be lowercase alphanumerics and hyphens.
# This also rejects absolute paths, "..", backslashes, spaces and dots.
_SEGMENT_PATTERN = re.compile(r"^[a-z0-9-]+$")
```

Then add the function (place it above the private helpers, after `save_upscaled_image`):

```python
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
            "each '/'-separated segment must match [a-z0-9-] "
            "(lowercase letters, digits, hyphen)",
        )
    return root / subfolder
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest src/webui_forge_maestro/output_test.py -v`
Expected: PASS (existing save tests plus all new `resolve_subfolder` tests).

- [ ] **Step 5: Commit**

```bash
git add src/webui_forge_maestro/output.py src/webui_forge_maestro/output_test.py
git commit -m "output: add resolve_subfolder for validated output subfolders"
```

---

## Task 3: Wire `subfolder` into `generate_image`

**Files:**
- Modify: `src/webui_forge_maestro/server.py`
- Test: `src/webui_forge_maestro/server_test.py`

- [ ] **Step 1: Replace the obsolete `output_path` test and add new ones**

In `src/webui_forge_maestro/server_test.py`:

First, extend the error import: change the existing `from webui_forge_maestro.errors import ForgeEmptyResponseError` to `from webui_forge_maestro.errors import ForgeEmptyResponseError, InvalidSubfolderError`.

Delete the entire `test_generate_image_respects_output_path_override` function (it references the removed `output_path` parameter).

In its place, add:

```python
def test_generate_image_routes_into_subfolder(fake_forge: Mock, tmp_path: Path) -> None:
    settings = Settings(
        webui_url=HttpUrl("http://forge.test"),
        output_dir=tmp_path,
    )
    fake_forge.txt2img.return_value = Txt2ImgResponse(
        images=[
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgAAIAAAUAAen63NgAAAAASUVORK5CYII="
        ]
    )
    fake_forge.png_info.return_value = ""
    handlers = ToolHandlers(fake_forge, settings)

    result = handlers.generate_image(prompt="a cat", subfolder="flowers/red")

    assert Path(result[0]["path"]).parent == (tmp_path / "flowers" / "red").resolve()


def test_generate_image_rejects_bad_subfolder_before_calling_forge(
    fake_forge: Mock, settings: Settings
) -> None:
    handlers = ToolHandlers(fake_forge, settings)

    with pytest.raises(InvalidSubfolderError):
        handlers.generate_image(prompt="a cat", subfolder="cat.png")

    fake_forge.txt2img.assert_not_called()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/webui_forge_maestro/server_test.py -k "subfolder" -v`
Expected: FAIL — `generate_image` has no `subfolder` parameter (`TypeError: unexpected keyword argument 'subfolder'`).

- [ ] **Step 3: Implement the wiring**

In `src/webui_forge_maestro/server.py`:

Extend the output import to include the helper:

```python
from webui_forge_maestro.output import (
    resolve_subfolder,
    save_generated_image,
    save_upscaled_image,
)
```

In `generate_image`, change the signature line `output_path: str | None = None,` to `subfolder: str | None = None,`.

Update the docstring to:

```python
        """Generate one or more images via Forge's txt2img endpoint and save each to disk.

        Files always land under the configured output root with an
        auto-generated uuid7 name. Pass ``subfolder`` (e.g. ``flowers`` or
        ``flowers/red``) to group a batch; you cannot choose the root or the
        filename. To keep a file elsewhere, copy or move it after generation.
        """
```

Resolve the destination *first* (so a bad subfolder fails before the Forge call). Move the dest-dir computation to the top of the method body and delete the old line near the save loop. The body becomes:

```python
        dest_dir = resolve_subfolder(self._settings.output_dir, subfolder)
        request = Txt2ImgRequest(
            prompt=prompt,
            negative_prompt=negative_prompt,
            steps=steps,
            width=width,
            height=height,
            cfg_scale=cfg_scale,
            sampler_name=sampler_name,
            scheduler=scheduler_name,  # input name → wire name
            seed=seed,
            n_iter=batch_size,  # input name → wire name
            restore_faces=restore_faces,
            tiling=tiling,
            distilled_cfg_scale=distilled_cfg_scale,
            # Routes the result through Forge's WebUI save pipeline so each
            # generation lands in the user's configured archive with
            # WebUI-style metadata — independent of where we write the file
            # client-side below.
            save_images=True,
        )
        response = self._forge.txt2img(request)
        if not response.images:
            raise ForgeEmptyResponseError(self._forge.base_url, "/sdapi/v1/txt2img")

        results: list[dict[str, str]] = []
        for b64_image in response.images:
            data_url = (
                b64_image if b64_image.startswith("data:") else f"data:image/png;base64,{b64_image}"
            )
            info = self._forge.png_info(data_url)
            path = save_generated_image(b64_image, info=info, dest_dir=dest_dir)
            results.append({"path": str(path), "parameters": info})
        return results
```

(The only changes vs. current: `dest_dir = resolve_subfolder(...)` moved to the top, and the old `dest_dir = Path(output_path) if output_path else self._settings.output_dir` line removed.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest src/webui_forge_maestro/server_test.py -v`
Expected: PASS (all server tests, including the two new `generate_image` subfolder tests; the deleted `output_path` test is gone).

- [ ] **Step 5: Commit**

```bash
git add src/webui_forge_maestro/server.py src/webui_forge_maestro/server_test.py
git commit -m "server: swap generate_image output_path for validated subfolder"
```

---

## Task 4: Wire `subfolder` into `upscale_images`

**Files:**
- Modify: `src/webui_forge_maestro/server.py`
- Test: `src/webui_forge_maestro/server_test.py`

- [ ] **Step 1: Write the failing tests**

Append to `src/webui_forge_maestro/server_test.py`:

```python
def test_upscale_images_routes_into_subfolder(fake_forge: Mock, tmp_path: Path) -> None:
    from webui_forge_maestro.models import ExtraBatchImagesResponse

    settings = Settings(
        webui_url=HttpUrl("http://forge.test"),
        output_dir=tmp_path / "out",
    )
    source = tmp_path / "cat.png"
    source.write_bytes(b"FAKE")
    fake_forge.extra_batch_images.return_value = ExtraBatchImagesResponse(
        images=[
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgAAIAAAUAAen63NgAAAAASUVORK5CYII="
        ]
    )
    handlers = ToolHandlers(fake_forge, settings)

    result = handlers.upscale_images(images=[str(source)], subfolder="batch-1")

    assert Path(result[0]["path"]).parent == (tmp_path / "out" / "batch-1").resolve()


def test_upscale_images_rejects_bad_subfolder_before_calling_forge(
    fake_forge: Mock, settings: Settings, tmp_path: Path
) -> None:
    source = tmp_path / "cat.png"
    source.write_bytes(b"FAKE")
    handlers = ToolHandlers(fake_forge, settings)

    with pytest.raises(InvalidSubfolderError):
        handlers.upscale_images(images=[str(source)], subfolder="out.png")

    fake_forge.extra_batch_images.assert_not_called()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/webui_forge_maestro/server_test.py -k "upscale_images and subfolder" -v`
Expected: FAIL — `upscale_images` has no `subfolder` parameter (`TypeError: unexpected keyword argument 'subfolder'`).

- [ ] **Step 3: Implement the wiring**

In `src/webui_forge_maestro/server.py`, in `upscale_images`:

Change the signature line `output_path: str | None = None,` to `subfolder: str | None = None,`.

Update the docstring to:

```python
        """Upscale one or more images on disk via Forge's extra-batch-images endpoint.

        Outputs land under the configured output root as
        ``upscaled_<original-name>``. Pass ``subfolder`` to group them; you
        cannot choose the root.
        """
```

Resolve the destination *first*, before reading the source files. Insert at the very top of the method body (before the `encoded = [...]` comprehension):

```python
        dest_dir = resolve_subfolder(self._settings.output_dir, subfolder)
```

and delete the existing `dest_dir = Path(output_path) if output_path else self._settings.output_dir` line that currently sits after the empty-response check. The rest of the method is unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest src/webui_forge_maestro/server_test.py -v`
Expected: PASS (all server tests, including the two new `upscale_images` subfolder tests).

- [ ] **Step 5: Commit**

```bash
git add src/webui_forge_maestro/server.py src/webui_forge_maestro/server_test.py
git commit -m "server: swap upscale_images output_path for validated subfolder"
```

---

## Task 5: Documentation & backlog cleanup

**Files:**
- Modify: `README.md`
- Modify: `BACKLOG.md`
- Modify: `CLAUDE.md`

No tests — docs only. Verify with the full suite + linters at the end.

- [ ] **Step 1: Add the "Output directory" README section**

In `README.md`, insert this new section immediately after the `REQUEST_TIMEOUT` note paragraph (the one ending "dividing your previous value by 1000.") and before `## Registering with Claude Code`:

```markdown
## Output directory

`SD_OUTPUT_DIR` is a **scratch area** — treat it like `/tmp`. Generated and
upscaled images land there under auto-generated `sd_<uuid7>.png` /
`upscaled_<name>` filenames. You never choose the filename, and a tool call
never chooses the root.

The durable store is Forge's own archive: every `generate_image` call sets
`save_images=true`, so Forge also writes each generation into its configured
`outdir_txt2img_samples`. Anything you want to keep somewhere specific, copy
or move out of the scratch area afterwards (`cp`/`mv`).

To group a batch, pass an optional `subfolder` to `generate_image` /
`upscale_images` — e.g. `flowers` or `flowers/red`, created under the root.
Subfolder names allow lowercase letters, digits, hyphens and `/`; a name that
looks like a file (ends in `.png`, `.jpg`, …) is rejected, because the
filename is generated for you.
```

- [ ] **Step 2: Update the tool bullets**

In `README.md`, under `## Tools exposed`, replace the `generate_image` bullet:

```markdown
- `generate_image` — txt2img with full parameter control. Returns an
  array of `{path, parameters}` per saved file; `parameters` is the
  human-readable string from Forge's `/sdapi/v1/png-info`, also embedded
  in the PNG's EXIF `ImageDescription`. Optional `subfolder` groups the
  batch under the output root (see [Output directory](#output-directory)).
```

and replace the `upscale_images` bullet:

```markdown
- `upscale_images` — upscale one or more files via the `extra-batch-images`
  endpoint. Writes `upscaled_<original-name>` under the output dir; optional
  `subfolder` groups them (see [Output directory](#output-directory)).
```

- [ ] **Step 3: Remove implemented BACKLOG items**

In `BACKLOG.md`, delete the entire `## Output management` section (the heading and all three bullets: caller-controlled subfolders, hide `output_path`, push back on file-shaped paths). Also delete the `## Workflow` bullet "**Document the temporary-artefact mental model.**" (the whole bullet). Leave the "**Pull before working.**" bullet and the `## Defaults` section intact.

After the edit, `BACKLOG.md` jumps from the end of `## Defaults` straight to `## Workflow`, and `## Workflow` contains only the "Pull before working" bullet.

- [ ] **Step 4: Update the CLAUDE.md architecture line**

In `CLAUDE.md`, under "Six modules under `src/webui_forge_maestro/`:", replace:

```markdown
- `output.py` — base64 → PNG file, with optional EXIF embedding
```

with:

```markdown
- `output.py` — base64 → PNG file (optional EXIF embedding); `resolve_subfolder`
  validates a caller subfolder under the configured output root
```

- [ ] **Step 5: Full verification**

Run each and confirm clean:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run pyright
```

Expected: all tests pass; ruff reports no issues; format check clean; pyright reports 0 errors. If `ruff format --check` flags files, run `uv run ruff format` and re-stage.

- [ ] **Step 6: Commit**

```bash
git add README.md BACKLOG.md CLAUDE.md
git commit -m "docs: document output subfolders and scratch-area model"
```

---

## Done criteria

- `generate_image` and `upscale_images` accept `subfolder` (not `output_path`); no parameter can point outside the configured root.
- Valid subfolders (`flowers`, `flowers/red`) route saves under the root; file-shaped and out-of-charset subfolders raise `InvalidSubfolderError` before any Forge call.
- README documents the scratch-area model and `subfolder`; BACKLOG no longer lists the implemented items; CLAUDE.md mentions `resolve_subfolder`.
- `uv run pytest`, `uv run ruff check`, `uv run ruff format --check`, `uv run pyright` all clean.
