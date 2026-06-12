import base64
import json
from pathlib import Path

import httpx
import pytest
import respx
import respx.models
from pydantic import HttpUrl, SecretStr

from webui_forge_maestro.config import Settings
from webui_forge_maestro.errors import ForgeAPIError, ForgeUnreachableError
from webui_forge_maestro.forge import ForgeClient
from webui_forge_maestro.models import ExtraBatchImageItem, ExtraBatchImagesRequest, Txt2ImgRequest


@pytest.fixture
def settings() -> Settings:
    return Settings(
        webui_url=HttpUrl("http://forge.test"),
        output_dir=Path("/tmp/out"),
    )


@pytest.fixture
def client(settings: Settings) -> ForgeClient:
    return ForgeClient(settings)


@respx.mock
def test_list_upscalers_returns_parsed_entries(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "name": "ESRGAN_4x",
                    "model_name": None,
                    "model_path": None,
                    "model_url": None,
                    "scale": 4.0,
                },
                {
                    "name": "R-ESRGAN 4x+",
                    "model_name": "RealESRGAN_x4plus",
                    "model_path": "/models/RealESRGAN_x4plus.pth",
                    "model_url": "https://example.com/RealESRGAN_x4plus.pth",
                    "scale": 4.0,
                },
            ],
        )
    )

    upscalers = client.list_upscalers()

    assert [u.name for u in upscalers] == ["ESRGAN_4x", "R-ESRGAN 4x+"]
    assert upscalers[1].model_name == "RealESRGAN_x4plus"


@respx.mock
def test_list_upscalers_raises_forge_unreachable_on_connect_error(
    client: ForgeClient,
) -> None:
    respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        side_effect=httpx.ConnectError("connection refused")
    )

    with pytest.raises(ForgeUnreachableError) as exc:
        client.list_upscalers()
    assert str(exc.value).startswith("[Forge http://forge.test] unreachable:")
    assert "connection refused" in str(exc.value)


@respx.mock
def test_list_upscalers_raises_api_error_on_500(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        return_value=httpx.Response(500, text="internal server error")
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.list_upscalers()
    assert str(exc.value) == (
        "[Forge http://forge.test/sdapi/v1/upscalers] HTTP 500: internal server error"
    )
    assert exc.value.status == 500
    assert exc.value.path == "/sdapi/v1/upscalers"


@respx.mock
def test_client_sends_basic_auth_when_configured() -> None:
    settings = Settings(
        webui_url=HttpUrl("http://forge.test"),
        output_dir=Path("/tmp/out"),
        auth_user="alice",
        auth_pass=SecretStr("hunter2"),
    )
    client = ForgeClient(settings)
    route = respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        return_value=httpx.Response(200, json=[])
    )

    client.list_upscalers()

    last_call: respx.models.Call = route.calls.last
    auth_header = last_call.request.headers.get("authorization", "")
    assert auth_header.startswith("Basic ")
    decoded = base64.b64decode(auth_header.removeprefix("Basic ")).decode("ascii")
    assert decoded == "alice:hunter2"


@respx.mock
def test_list_models_returns_parsed_entries(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/sd-models").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "title": "sd_xl_base_1.0 [31e35c80fc]",
                    "model_name": "sd_xl_base_1.0",
                    "hash": "31e35c80fc",
                    "sha256": "31e35c80fc7e0d2c...",
                    "filename": "/models/sd_xl_base_1.0.safetensors",
                    "config": None,
                },
                {
                    "title": "flux1-dev [4af6c1d6a3]",
                    "model_name": "flux1-dev",
                    "hash": "4af6c1d6a3",
                    "sha256": "4af6c1d6a3b9...",
                    "filename": "/models/flux1-dev.safetensors",
                    "config": None,
                },
            ],
        )
    )

    models = client.list_models()

    assert [m.title for m in models] == [
        "sd_xl_base_1.0 [31e35c80fc]",
        "flux1-dev [4af6c1d6a3]",
    ]


@respx.mock
def test_set_model_sends_correct_payload(client: ForgeClient) -> None:
    route = respx.post("http://forge.test/sdapi/v1/options").mock(
        return_value=httpx.Response(200, json={})
    )

    client.set_model("flux1-dev")

    assert route.called
    last_call: respx.models.Call = route.calls.last
    body = json.loads(last_call.request.content)
    assert body == {"sd_model_checkpoint": "flux1-dev"}


@respx.mock
def test_set_model_raises_on_500(client: ForgeClient) -> None:
    respx.post("http://forge.test/sdapi/v1/options").mock(
        return_value=httpx.Response(500, text="model not found")
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.set_model("nope")
    assert str(exc.value).startswith("[Forge http://forge.test/sdapi/v1/options] HTTP 500:")


@respx.mock
def test_get_list_raises_api_error_when_response_is_not_a_list(
    client: ForgeClient,
) -> None:
    respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        return_value=httpx.Response(200, json={"oops": "dict, not list"})
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.list_upscalers()
    assert str(exc.value) == (
        "[Forge http://forge.test/sdapi/v1/upscalers] HTTP 200: Expected JSON array, got dict"
    )
    assert exc.value.status == 200


@respx.mock
def test_txt2img_sends_full_payload_and_parses_images(
    client: ForgeClient,
) -> None:
    route = respx.post("http://forge.test/sdapi/v1/txt2img").mock(
        return_value=httpx.Response(200, json={"images": ["BASE64IMAGE1", "BASE64IMAGE2"]})
    )
    request = Txt2ImgRequest(
        prompt="a cat",
        negative_prompt="blurry",
        steps=4,
        width=1024,
        height=1024,
        cfg_scale=1.0,
        sampler_name="Euler",
        scheduler="Simple",
        seed=-1,
        n_iter=1,
        restore_faces=False,
        tiling=False,
        distilled_cfg_scale=3.5,
        save_images=True,
    )

    response = client.txt2img(request)

    body = json.loads(route.calls.last.request.content)
    assert body["prompt"] == "a cat"
    assert body["n_iter"] == 1
    assert body["scheduler"] == "Simple"
    assert body["distilled_cfg_scale"] == 3.5
    assert body["save_images"] is True
    assert response.images == ["BASE64IMAGE1", "BASE64IMAGE2"]


@respx.mock
def test_png_info_returns_info_string(client: ForgeClient) -> None:
    respx.post("http://forge.test/sdapi/v1/png-info").mock(
        return_value=httpx.Response(200, json={"info": "Steps: 4, Seed: 42"})
    )

    result = client.png_info("data:image/png;base64,FAKE")

    assert result == "Steps: 4, Seed: 42"


@respx.mock
def test_extra_batch_images_sends_payload_and_parses_response(
    client: ForgeClient,
) -> None:
    route = respx.post("http://forge.test/sdapi/v1/extra-batch-images").mock(
        return_value=httpx.Response(200, json={"images": ["UPSCALED1"]})
    )
    request = ExtraBatchImagesRequest(
        resize_mode=0,
        show_extras_results=True,
        gfpgan_visibility=0,
        codeformer_visibility=0,
        codeformer_weight=0,
        upscaling_resize=4.0,
        upscaling_resize_w=512,
        upscaling_resize_h=512,
        upscaling_crop=True,
        upscaler_1="R-ESRGAN 4x+",
        upscaler_2="None",
        extras_upscaler_2_visibility=0,
        upscale_first=False,
        imageList=[ExtraBatchImageItem(data="RAW", name="cat.png")],
    )

    response = client.extra_batch_images(request)

    assert response.images == ["UPSCALED1"]
    body = json.loads(route.calls.last.request.content)
    assert body["imageList"] == [{"data": "RAW", "name": "cat.png"}]
    assert body["upscale_first"] is False


def test_client_exposes_stripped_base_url(settings: Settings) -> None:
    client = ForgeClient(settings)
    # Settings fixture uses http://forge.test (no trailing slash); pydantic
    # HttpUrl coerces it to "http://forge.test/" but we expect the stripped form.
    assert client.base_url == "http://forge.test"


def test_client_strips_trailing_slash_in_base_url() -> None:
    settings = Settings(
        webui_url=HttpUrl("http://forge.test/"),
        output_dir=Path("/tmp/out"),
    )
    client = ForgeClient(settings)
    assert client.base_url == "http://forge.test"


@respx.mock
def test_post_retries_once_on_errno_19_then_succeeds(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.post("http://forge.test/sdapi/v1/options").mock(
        side_effect=[
            httpx.Response(500, text="OSError: [Errno 19] No such device: '/mnt/archive'"),
            httpx.Response(200, json={}),
        ]
    )

    client.set_model("flux1-dev")

    assert route.call_count == 2
    assert slept == [3.0]


@respx.mock
def test_get_retries_once_on_errno_19_then_succeeds(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        side_effect=[
            httpx.Response(500, text="OSError: [Errno 19] No such device: '/mnt/models'"),
            httpx.Response(200, json=[]),
        ]
    )

    upscalers = client.list_upscalers()

    assert route.call_count == 2
    assert slept == [3.0]
    assert upscalers == []


@respx.mock
def test_post_raises_after_retry_when_errno_19_persists(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.post("http://forge.test/sdapi/v1/options").mock(
        side_effect=[
            httpx.Response(500, text="OSError: [Errno 19] No such device: first"),
            httpx.Response(500, text="OSError: [Errno 19] No such device: second"),
        ]
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.set_model("flux1-dev")
    assert exc.value.body == "OSError: [Errno 19] No such device: second"
    assert route.call_count == 2
    assert slept == [3.0]


@respx.mock
def test_post_raises_with_second_body_when_retry_returns_different_error(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.post("http://forge.test/sdapi/v1/options").mock(
        side_effect=[
            httpx.Response(500, text="OSError: [Errno 19] No such device"),
            httpx.Response(500, text="unrelated server error"),
        ]
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.set_model("flux1-dev")
    assert exc.value.body == "unrelated server error"
    assert exc.value.status == 500
    assert route.call_count == 2
    assert slept == [3.0]


@respx.mock
def test_post_does_not_retry_on_non_errno_19_500(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.post("http://forge.test/sdapi/v1/options").mock(
        return_value=httpx.Response(500, text="model not found"),
    )

    with pytest.raises(ForgeAPIError):
        client.set_model("nope")
    assert route.call_count == 1
    assert slept == []


@respx.mock
def test_get_does_not_retry_on_connect_error(
    client: ForgeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)
    route = respx.get("http://forge.test/sdapi/v1/upscalers").mock(
        side_effect=httpx.ConnectError("connection refused"),
    )

    with pytest.raises(ForgeUnreachableError):
        client.list_upscalers()
    assert route.call_count == 1
    assert slept == []


@respx.mock
def test_get_current_model_name_returns_checkpoint(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/options").mock(
        return_value=httpx.Response(
            200,
            json={"sd_model_checkpoint": "flux1-dev [4af6c1d6a3]"},
        )
    )

    result = client.get_current_model_name()

    assert result == "flux1-dev [4af6c1d6a3]"


@respx.mock
def test_get_current_model_name_returns_none_when_absent(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/options").mock(return_value=httpx.Response(200, json={}))

    result = client.get_current_model_name()

    assert result is None


@respx.mock
def test_get_current_model_name_raises_forge_api_error_on_500(client: ForgeClient) -> None:
    respx.get("http://forge.test/sdapi/v1/options").mock(
        return_value=httpx.Response(500, text="internal server error")
    )

    with pytest.raises(ForgeAPIError) as exc:
        client.get_current_model_name()
    assert str(exc.value).startswith("[Forge http://forge.test/sdapi/v1/options] HTTP 500:")
    assert exc.value.status == 500
    assert exc.value.path == "/sdapi/v1/options"
