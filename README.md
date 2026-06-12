# webui-forge-maestro

A personal Python MCP server that exposes Stable Diffusion WebUI Forge's
`/sdapi/v1/*` HTTP API to Claude Code (and any other MCP client).

## What this is — and what it isn't

A from-scratch Python port of [`Ichigo3766/image-gen-mcp`][upstream],
written to learn the MCP protocol surface end-to-end and to provide a
foundation for personal tweaks (custom defaults, output handling,
Forge-only extras, etc.).

It is **not** trying to replace the upstream MCP. If you want a
battle-tested image-gen MCP, use [`Ichigo3766/image-gen-mcp`][upstream]
directly — the project this one ports from. The two are not maintained
in lockstep.

> **Status: experimental.**

[upstream]: https://github.com/Ichigo3766/image-gen-mcp

## Prerequisites

- A running Forge instance launched with `--api`. Browser UI alone isn't
  enough; the HTTP API has to be exposed.
- Sanity check:
  ```sh
  curl http://your-forge-host.example.local/sdapi/v1/sd-models
  ```
  should return a JSON array of checkpoint entries.
- Python 3.14 (version pinned in `.python-version`).
- [`uv`](https://docs.astral.sh/uv/).

## Install

```sh
git clone https://github.com/Odalrick/webui-forge-maestro.git
cd webui-forge-maestro
uv sync --locked
```

## Configuration

All configuration is through environment variables. Every variable is
optional; defaults match upstream `Ichigo3766/image-gen-mcp` exactly.

| Variable                  | Default                  | Purpose                                                        |
|---------------------------|--------------------------|----------------------------------------------------------------|
| `SD_WEBUI_URL`            | `http://127.0.0.1:7860`  | Forge HTTP base URL                                            |
| `SD_OUTPUT_DIR`           | `./output`               | Where generated/upscaled images land                           |
| `SD_AUTH_USER`            | *(unset)*                | Basic-auth user (both `_USER` and `_PASS` required to enable)  |
| `SD_AUTH_PASS`            | *(unset)*                | Basic-auth password                                            |
| `REQUEST_TIMEOUT`         | `300`                    | HTTP timeout in seconds                                        |
| `SD_RESIZE_MODE`          | `0`                      | `0` = multiplier mode, `1` = explicit dimensions               |
| `SD_UPSCALE_MULTIPLIER`   | `4`                      | Default multiplier when `SD_RESIZE_MODE=0`                     |
| `SD_UPSCALE_WIDTH`        | `512`                    | Target width when `SD_RESIZE_MODE=1`                           |
| `SD_UPSCALE_HEIGHT`       | `512`                    | Target height when `SD_RESIZE_MODE=1`                          |
| `SD_UPSCALER_1`           | `R-ESRGAN 4x+`           | Default primary upscaler                                       |
| `SD_UPSCALER_2`           | `None`                   | Default secondary upscaler (literal string `None` = disabled)  |
| `SD_DEFAULTS_FILE`        | `~/.config/webui-forge-maestro/defaults.json` (XDG) | Per-model default parameters for `generate_image` |

Note that the `REQUEST_TIMEOUT` unit differs from upstream's: upstream reads it as
milliseconds (default `300_000`); this server reads it as seconds (default `300`).
Migrating from upstream means dividing your previous value by 1000.

## Output directory

`SD_OUTPUT_DIR` is a **scratch area** — treat it like `/tmp`. Generated and
upscaled images land there under auto-generated `sd_<uuid7>.png` /
`upscaled_<original-name>` filenames. You never choose the filename, and a tool call
never chooses the root.

The durable store is Forge's own archive: every `generate_image` call sets
`save_images=true`, so Forge also writes each generation into its configured
`outdir_txt2img_samples`. Anything you want to keep somewhere specific, copy
or move out of the scratch area afterwards (`cp`/`mv`).

To group a batch, pass an optional `subfolder` to `generate_image` /
`upscale_images` — e.g. `flowers` or `flowers/red`, created under the root.
A subfolder is one or more `/`-separated segments; each segment must be
non-empty and contain only lowercase letters, digits, and hyphens. A name
that looks like a file (ends in `.png`, `.jpg`, …) is rejected, because the
filename is generated for you.

## Per-model defaults

`generate_image` resolves each omitted parameter in precedence order:
**explicit caller argument → saved per-model default → built-in global default**
(steps=25, width=1024, height=1024, cfg\_scale=7.0, sampler="Euler",
scheduler="Simple", distilled\_cfg\_scale=3.5).

Defaults are keyed by the checkpoint's hash-free `model_name` and applied to
whichever checkpoint is currently active — the server resolves the active model
automatically, so you don't have to pass a model name at generate time.

**Dial-in workflow:** tune a generation until it looks right, then persist those
settings with `set_model_defaults`:

```
set_model_defaults(model="<model_name>", steps=30, cfg_scale=6.0)
```

Only the fields you pass are updated (merge, not replace). Inspect saved values
with `get_model_defaults(model="<model_name>")` (one model) or
`list_model_defaults()` (all models).

Only the visual knobs are defaultable: `steps`, `width`, `height`, `cfg_scale`,
`sampler_name`, `scheduler_name`, `distilled_cfg_scale`. Seed, batch size, and
the boolean toggles (`restore_faces`, `tiling`) are not.

Defaults are stored in the file pointed to by `SD_DEFAULTS_FILE` (default
`~/.config/webui-forge-maestro/defaults.json`). The file is yours to edit,
version, and back up — the server never touches a git repo.

## Registering with Claude Code

```sh
mkdir -p ~/path/to/output

claude mcp add maestro-webui-forge --scope local -- \
  env \
    SD_WEBUI_URL=http://your-forge-host.example.local \
    SD_OUTPUT_DIR=$HOME/path/to/output \
  uv run --project /path/to/webui-forge-maestro webui-forge-maestro
```

`--scope local` registers the server only for the directory you ran the
command from (and its subdirectories), which avoids loading the MCP in
sessions where Forge isn't reachable.

## Tools exposed

- `generate_image` — txt2img with full parameter control. Omitted parameters
  fall back to per-model defaults then global defaults
  (see [Per-model defaults](#per-model-defaults)). Returns an array of
  `{path, parameters}` per saved file; `parameters` is the human-readable
  string from Forge's `/sdapi/v1/png-info`, also embedded in the PNG's EXIF
  `ImageDescription`. Optional `subfolder` groups the batch under the output
  root (see [Output directory](#output-directory)).
- `get_sd_models` — list available checkpoint titles.
- `set_sd_model` — switch the active checkpoint by `model_name`.
- `get_sd_upscalers` — list available upscaler names.
- `upscale_images` — upscale one or more files via the `extra-batch-images`
  endpoint. Writes `upscaled_<original-name>` under the output dir; optional
  `subfolder` groups them (see [Output directory](#output-directory)).
- `set_model_defaults` — save or merge per-model defaults for `generate_image`;
  only the fields you pass are updated
  (see [Per-model defaults](#per-model-defaults)).
- `get_model_defaults` — return saved defaults for one model by `model_name`
  (see [Per-model defaults](#per-model-defaults)).
- `list_model_defaults` — return saved defaults for every model
  (see [Per-model defaults](#per-model-defaults)).

LoRAs aren't a separate tool — pass them inline in the prompt as
`<lora:name:weight>` exactly like in the WebUI.

## Differences from upstream

Intentional behavioural divergences from
[`Ichigo3766/image-gen-mcp`][upstream]. Anything *not* on this list is
either a bug in this repo or upstream getting there first.

- **Saner `generate_image` defaults.** `steps=25`, `cfg_scale=7`
  instead of upstream's `4` / `1` (Flux-Lightning territory). SD-family
  models are the common case; Flux callers can still override per-call.
- **Server-side archive.** Every `generate_image` call sets
  `save_images=true` on the txt2img payload, so Forge mirrors each
  generation into its own `outdir_txt2img_samples` (with WebUI-style
  metadata) on top of the client-side copy this server writes. Upstream
  doesn't, so API-driven generations are absent from Forge's archive
  there.
- **Filename ordering.** Generated PNGs are named `sd_<uuid7>.png`;
  upstream uses UUIDv4. UUIDv7 puts a millisecond timestamp in the high
  bits, so `ls -1` (or any sort-by-name file browser) shows generations
  in chronological order without a separate sort step.
- **`REQUEST_TIMEOUT` is in seconds.** Upstream reads the same variable
  as milliseconds. Migration math is in the [Configuration](#configuration)
  note above the table.

## Acknowledgements

This server is a from-scratch Python implementation of
[`Ichigo3766/image-gen-mcp`][upstream], which is MIT-licensed. The
upstream is the project of record for everything the WebUI API supports;
this fork exists for personal learning and customisation. See
[Differences from upstream](#differences-from-upstream) for the
intentional divergences.

## License

MIT — see [LICENSE](LICENSE).
