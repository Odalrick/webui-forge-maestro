"""MCP server wiring.

``ToolHandlers`` holds one method per tool — testable directly with a fake
``ForgeClient``. ``create_server`` registers each method as an MCP tool on
a fresh ``FastMCP`` instance.
"""

import base64
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from webui_forge_maestro import defaults as defaults_store
from webui_forge_maestro.config import Settings
from webui_forge_maestro.errors import ForgeEmptyResponseError
from webui_forge_maestro.forge import ForgeClient
from webui_forge_maestro.models import (
    ExtraBatchImageItem,
    ExtraBatchImagesRequest,
    Txt2ImgRequest,
)
from webui_forge_maestro.output import (
    resolve_subfolder,
    save_generated_image,
    save_upscaled_image,
)

_DEFAULT_STEPS = 25
_DEFAULT_WIDTH = 1024
_DEFAULT_HEIGHT = 1024
_DEFAULT_CFG_SCALE = 7.0
_DEFAULT_SAMPLER_NAME = "Euler"
_DEFAULT_SCHEDULER_NAME = "Simple"
_DEFAULT_DISTILLED_CFG_SCALE = 3.5


def _resolve[T](explicit: T | None, per_model: T | None, fallback: T) -> T:
    """First non-None of: explicit caller value, per-model default, global fallback."""
    if explicit is not None:
        return explicit
    if per_model is not None:
        return per_model
    return fallback


class ToolHandlers:
    def __init__(self, forge: ForgeClient, settings: Settings) -> None:
        self._forge = forge
        self._settings = settings

    def _resolve_active_model_name(self) -> str | None:
        """Map the active Forge checkpoint to its hash-free model_name, or None."""
        current = self._forge.get_current_model_name()
        if current is None:
            return None
        for model in self._forge.list_models():
            if current in (model.title, model.model_name):
                return model.model_name
        return None

    def get_sd_upscalers(self) -> list[str]:
        """Return the names of all upscalers available in Forge."""
        return [u.name for u in self._forge.list_upscalers()]

    def get_sd_models(self) -> list[str]:
        """Return the titles of all checkpoints available in Forge."""
        return [m.title for m in self._forge.list_models()]

    def set_sd_model(self, model_name: str) -> str:
        """Switch the active Stable Diffusion checkpoint to ``model_name``."""
        self._forge.set_model(model_name)
        return f"Model set to: {model_name}"

    def generate_image(
        self,
        prompt: str,
        negative_prompt: str = "",
        steps: int | None = None,
        width: int | None = None,
        height: int | None = None,
        cfg_scale: float | None = None,
        sampler_name: str | None = None,
        scheduler_name: str | None = None,
        seed: int = -1,
        batch_size: int = 1,
        restore_faces: bool = False,
        tiling: bool = False,
        distilled_cfg_scale: float | None = None,
        subfolder: str | None = None,
    ) -> list[dict[str, str]]:
        """Generate one or more images via Forge's txt2img endpoint and save each to disk.

        Files always land under the configured output root with an
        auto-generated uuid7 name. Pass ``subfolder`` (e.g. ``flowers`` or
        ``flowers/red``) to group a batch; you cannot choose the root or the
        filename. To keep a file elsewhere, copy or move it after generation.
        Defaults for steps/size/cfg/sampler/scheduler are resolved per active
        model (see set_model_defaults) when not given explicitly.
        """
        dest_dir = resolve_subfolder(self._settings.output_dir, subfolder)
        # Resolving the active model takes two extra Forge calls (current
        # checkpoint + model list); a failure in either aborts the generation
        # before txt2img, which is fine — Forge is unreachable anyway.
        model_name = self._resolve_active_model_name()
        per_model = None
        if model_name is not None:
            per_model = defaults_store.get_model_defaults(self._settings.defaults_file, model_name)
        if per_model is None:
            per_model = defaults_store.ModelDefaults()
        steps = _resolve(steps, per_model.steps, _DEFAULT_STEPS)
        width = _resolve(width, per_model.width, _DEFAULT_WIDTH)
        height = _resolve(height, per_model.height, _DEFAULT_HEIGHT)
        cfg_scale = _resolve(cfg_scale, per_model.cfg_scale, _DEFAULT_CFG_SCALE)
        sampler_name = _resolve(sampler_name, per_model.sampler_name, _DEFAULT_SAMPLER_NAME)
        scheduler_name = _resolve(scheduler_name, per_model.scheduler_name, _DEFAULT_SCHEDULER_NAME)
        distilled_cfg_scale = _resolve(
            distilled_cfg_scale, per_model.distilled_cfg_scale, _DEFAULT_DISTILLED_CFG_SCALE
        )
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

    def upscale_images(
        self,
        images: list[str],
        resize_mode: Literal["0", "1"] | None = None,
        upscaling_resize: float | None = None,
        upscaling_resize_w: int | None = None,
        upscaling_resize_h: int | None = None,
        upscaler_1: str | None = None,
        upscaler_2: str | None = None,
        subfolder: str | None = None,
    ) -> list[dict[str, str]]:
        """Upscale one or more images on disk via Forge's extra-batch-images endpoint.

        Outputs land under the configured output root as
        ``upscaled_<original-name>``. Pass ``subfolder`` to group them; you
        cannot choose the root.
        """
        dest_dir = resolve_subfolder(self._settings.output_dir, subfolder)
        encoded = [
            ExtraBatchImageItem(
                data=base64.b64encode(Path(p).read_bytes()).decode("ascii"),
                name=Path(p).name,
            )
            for p in images
        ]
        request = ExtraBatchImagesRequest(
            resize_mode=int(resize_mode) if resize_mode is not None else self._settings.resize_mode,
            show_extras_results=True,
            gfpgan_visibility=0,
            codeformer_visibility=0,
            codeformer_weight=0,
            upscaling_resize=(
                upscaling_resize
                if upscaling_resize is not None
                else self._settings.upscale_multiplier
            ),
            upscaling_resize_w=(
                upscaling_resize_w
                if upscaling_resize_w is not None
                else self._settings.upscale_width
            ),
            upscaling_resize_h=(
                upscaling_resize_h
                if upscaling_resize_h is not None
                else self._settings.upscale_height
            ),
            upscaling_crop=True,
            upscaler_1=upscaler_1 or self._settings.upscaler_1,
            upscaler_2=upscaler_2 or self._settings.upscaler_2,
            extras_upscaler_2_visibility=0,
            upscale_first=False,
            imageList=encoded,
        )
        response = self._forge.extra_batch_images(request)
        if not response.images:
            raise ForgeEmptyResponseError(self._forge.base_url, "/sdapi/v1/extra-batch-images")

        results: list[dict[str, str]] = []
        for source_path, b64_image in zip(images, response.images, strict=True):
            path = save_upscaled_image(
                b64_image,
                source_basename=Path(source_path).name,
                dest_dir=dest_dir,
            )
            results.append({"path": str(path)})
        return results

    def set_model_defaults(
        self,
        model: str,
        steps: int | None = None,
        width: int | None = None,
        height: int | None = None,
        cfg_scale: float | None = None,
        sampler_name: str | None = None,
        scheduler_name: str | None = None,
        distilled_cfg_scale: float | None = None,
    ) -> dict[str, object]:
        """Save/merge default generate_image parameters for one model (by
        hash-free ``model_name``). Only the fields you pass change; the rest of the
        model's saved defaults are preserved. Returns the model's full saved
        defaults after the merge."""
        patch = defaults_store.ModelDefaults(
            steps=steps,
            width=width,
            height=height,
            cfg_scale=cfg_scale,
            sampler_name=sampler_name,
            scheduler_name=scheduler_name,
            distilled_cfg_scale=distilled_cfg_scale,
        )
        merged = defaults_store.set_model_defaults(self._settings.defaults_file, model, patch)
        return {"model": model, "defaults": merged.model_dump(exclude_none=True)}

    def get_model_defaults(self, model: str) -> dict[str, object]:
        """Return the saved defaults for ``model`` (empty if none saved)."""
        saved = defaults_store.get_model_defaults(self._settings.defaults_file, model)
        return {"model": model, "defaults": saved.model_dump(exclude_none=True) if saved else {}}

    def list_model_defaults(self) -> dict[str, dict[str, object]]:
        """Return saved defaults for every model that has any, keyed by model_name."""
        saved = defaults_store.list_model_defaults(self._settings.defaults_file)
        return {model: defaults.model_dump(exclude_none=True) for model, defaults in saved.items()}


def create_server(handlers: ToolHandlers) -> FastMCP:
    mcp = FastMCP("maestro-webui-forge")
    mcp.tool()(handlers.get_sd_upscalers)
    mcp.tool()(handlers.get_sd_models)
    mcp.tool()(handlers.set_sd_model)
    mcp.tool()(handlers.generate_image)
    mcp.tool()(handlers.upscale_images)
    mcp.tool()(handlers.set_model_defaults)
    mcp.tool()(handlers.get_model_defaults)
    mcp.tool()(handlers.list_model_defaults)
    return mcp
