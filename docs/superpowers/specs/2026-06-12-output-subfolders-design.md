# Output subfolders — design

## Problem

The current output management is unhelpful in two specific ways:

1. **Naming confusion.** Callers (often an LLM acting as the caller) try to
   name a specific `.png` file via `output_path`. The tool silently treats
   that path as a directory and generates a random filename *inside* it,
   producing a surprising result like `output/cat.png/sd_<uuid>.png`.
2. **Files land "wherever".** `output_path` is a free-form lever pointing at
   any absolute or relative directory, so generated files scatter outside the
   intended scratch root.

The mental model we want to enforce instead:

- Files **always** land under one configured output root (a scratch area,
  think `/tmp`).
- Callers may **sort** a batch into subfolders under that root.
- The filename is **always** an auto-generated uuid7 — callers never name it.
- To keep or relocate a file, the caller `cp`/`mv`s it out after generation.

## Scope

In scope: replace the `output_path` lever with an optional, validated
`subfolder` on `generate_image` and `upscale_images`; reject file-shaped and
out-of-charset subfolders; document the temporary-artefact mental model.

Out of scope (remain in BACKLOG): per-model default overrides, self-learning
defaults.

## Design

### 1. Tool surface change

In both `generate_image` and `upscale_images` (`server.py`), replace the
parameter:

```python
output_path: str | None = None
```

with:

```python
subfolder: str | None = None
```

Docstring semantics: *"Optional subfolder under the configured output root to
group this batch (e.g. `flowers` or `flowers/red`). Files are always written
under the root with an auto-generated uuid7 name; you cannot choose the root
or the filename. To keep a file elsewhere, `cp`/`mv` it after generation."*

The free-form root lever is gone from the documented surface entirely — there
is no longer any parameter that points outside the configured root.

**The root itself stays configurable, out-of-band.** It remains
`Settings.output_dir` (`config.py`), loaded from the `SD_OUTPUT_DIR`
environment variable (default `./output`) — unchanged by this work. Env vars
are the standard MCP configuration mechanism: the operator sets the root in
the MCP client's per-server `env` block. This change only removes the
*per-call* root lever; it does not touch how the root is configured.

### 2. Resolution + validation helper

New function in `output.py`:

```python
def resolve_subfolder(root: Path, subfolder: str | None) -> Path:
    """Resolve an optional caller subfolder under the output root.

    Returns ``root`` for ``None`` or ``""``. Otherwise validates the
    subfolder and returns ``root / subfolder``, guaranteed to stay under
    ``root``.
    """
```

Both tool methods call `resolve_subfolder(self._settings.output_dir, subfolder)`
to compute their `dest_dir`, replacing the current
`Path(output_path) if output_path else self._settings.output_dir`.

Validation order (first match wins, so the caller gets the most specific
message):

1. **`None` or `""`** → return `root` unchanged.
2. **File-shaped** — any `/`-separated segment ends in a known image suffix
   (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.tiff`) → raise with the
   "that's a filename, not a directory" hint. Hard reject, no escape hatch.
3. **Charset** — each `/`-separated segment must match `^[a-z0-9-]+$`
   (lowercase letters, digits, hyphen; `/` only as the segment separator).
   Anything else → reject, listing the allowed set. This also rejects absolute
   paths (leading `/`), `..`, backslashes, spaces, dots, and uppercase — none
   are in the charset.

Examples: `flowers` and `flowers/red` pass; `Flowers`, `cat.png`,
`../escape`, `/abs`, `a b`, `v1.5` all reject.

Dots are disallowed entirely. Allowing them would reopen the file-suffix
problem; easy to revisit later if a `v1-5`-style name proves too restrictive.

### 3. Error handling

A bad subfolder is caller input, not a Forge or filesystem failure, so it gets
a new branch off `MaestroError`, sibling to `ForgeError` and `LocalIOError`:

```python
class InvalidSubfolderError(MaestroError):
    """Caller passed a subfolder that isn't a safe relative directory name."""

    def __init__(self, subfolder: str, reason: str) -> None:
        super().__init__(f"[output] invalid subfolder {subfolder!r}: {reason}")
        self.subfolder = subfolder
        self.reason = reason
```

Same tagged-message convention (`[output] …`) as the rest of the taxonomy.
Validation runs *before* any Forge call, so a bad subfolder fails fast without
burning a generation.

### 4. Testing (TDD — tests first)

- `output_test.py` — unit-test `resolve_subfolder` directly:
  - happy paths: `None`, `""`, `flowers`, `flowers/red` → correct path under
    root;
  - file-shaped rejects: `cat.png`, `flowers/cat.jpeg`;
  - charset rejects: uppercase, dot, `..`, leading slash, space, backslash;
  - returned path is under `root`.
- `server_test.py` — both tool methods, with the fake `ForgeClient`:
  - a valid `subfolder` routes saves into the right dest dir;
  - a bad `subfolder` raises `InvalidSubfolderError` *before* the client is
    called (assert the fake client recorded no call).

### 5. Docs

- README — add the "temporary-artefact mental model" section: root is scratch
  like `/tmp`; the durable store is Forge's own archive (its `save_images`
  flag); `cp`/`mv` out anything to keep; subfolders sort within the root, you
  never name the root or the file.
- BACKLOG.md — remove all three "Output management" items and the "Document
  the temporary-artefact mental model" Workflow item; this implements them.
- CLAUDE.md — extend the `output.py` architecture line to mention subfolder
  resolution.

## Notes

- Implemented on branch `feat/output-subfolders` off `origin/main` (the retry
  work, PR #4, is already merged there).
