# webui-forge-maestro

Personal Python MCP server for Stable Diffusion WebUI Forge, mirroring the tool
surface of `Ichigo3766/image-gen-mcp`.

## Public-repo identity

This is a **public** repo. Before committing, verify:

```bash
git config user.name   # → Odalrick
git config user.email  # → odalrick@gmail.com
```

Both are set locally on this repo and MUST stay that way — the global git
identity points at the work address.

Do not commit personal hostnames (e.g. `*.annah.local`), absolute paths under
`~/workbench`, or anything else that ties the repo to a specific machine.
README and examples use placeholders.

## Upstream reference

The functional spec of record is `Ichigo3766/image-gen-mcp` pinned at commit
`0829260e`, checked out locally at `~/mcp/image-gen-mcp/`. Read it when in
doubt about tool semantics or response shapes. Any divergence is a bug in this
repo, not in upstream.

## Commands

```sh
uv sync --locked       # install / refresh deps (fails on lock drift)
uv run pytest          # tests — discovers *_test.py (not test_*.py)
uv run ruff check      # lint
uv run ruff format     # format
uv run pyright         # type-check, strict on src/
```

Python 3.14 (pinned in `.python-version`; ruff and pyright both target `py314`).

## Architecture

Seven modules under `src/webui_forge_maestro/`:

- `config.py` — `Settings` model, env-loaded
- `defaults.py` — per-model `generate_image` defaults: JSON load/save/merge keyed by `model_name`, read at generate time
- `errors.py` — exception taxonomy (`MaestroError` base, `ForgeError`
  trunk with three subclasses, plus `LocalIOError` for local file I/O)
- `forge.py` — typed `httpx` client for Forge's `/sdapi/v1/*` endpoints
- `models.py` — pydantic wire-shape models; field names match Forge's JSON
  exactly. Tool-input → wire-name translation (`scheduler_name` → `scheduler`,
  `batch_size` → `n_iter`) lives in `server.py`
- `output.py` — base64 → PNG file (optional EXIF embedding); `resolve_subfolder`
  validates a caller subfolder under the configured output root
- `server.py` — `ToolHandlers` class + `create_server` factory wiring FastMCP

Tool methods live as methods on `ToolHandlers` and are tested directly with a
fake `ForgeClient` — no `respx` needed at the server layer. `create_server`
just wires those methods into FastMCP. If you find yourself reaching for
`respx` in `server_test.py`, you're testing the wrong layer.

## Sync throughout — by design

One Forge instance, one GPU, one queue. The HTTP client and tool handlers are
synchronous on purpose, even though `httpx` supports async. Don't async-ify
without a concrete reason — concurrency on the client side just queues at the
server side anyway.

## Commit scopes

Conventional commits, scoped:

- `bootstrap` — initial repo setup, dependency wiring
- `config` — `Settings` and env loading
- `defaults` — per-model defaults store (`defaults.py`)
- `errors` — exception taxonomy in `errors.py`
- `forge` — HTTP client, wire-shape models
- `output` — file writing, EXIF
- `server` — FastMCP wiring, tool handlers
- `docs` — README, LICENSE, this file
- `chore` — anything else

## Releases & uv.lock

release-please bumps `pyproject.toml` on release but does not touch
`uv.lock`, so the editable self-entry (`webui-forge-maestro = "<old>"`) is
stale immediately after every release. Don't extend release-please to edit
the generated lockfile — just fix it inline in the next commit after a
release by running `uv sync` (or letting it happen organically) and folding
the one-line lock bump into whatever comes next.
