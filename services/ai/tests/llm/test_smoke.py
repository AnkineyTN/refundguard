"""Offline tests of scripts/llm_smoke.py. The script is never run against the real API here."""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from PIL import Image

from app.llm.errors import LLMConfigError
from app.llm.factory import build_llm_runner
from app.llm.fake import FakeLLMClient, FakeTimeout
from app.llm.runner import LLMRunner
from app.schemas.generated import LlmTier
from tests.llm.helpers import HAIKU, SONNET, build_runner

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "llm_smoke.py"
ANSWER = {"hand_visible": True, "finger_count": 3, "image_quality": "clear"}


@pytest.fixture(scope="module")
def smoke() -> ModuleType:
    spec = importlib.util.spec_from_file_location("llm_smoke_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def make_image(path: Path, size: tuple[int, int], *, mode: str = "RGB", fmt: str = "JPEG") -> Path:
    image = Image.new(mode, size, (200, 120, 40, 255) if mode == "RGBA" else (200, 120, 40))
    image.save(path, format=fmt)
    return path


@pytest.fixture
def fixtures_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "fixtures"
    directory.mkdir()
    (directory / "check_beat.json").write_text(json.dumps(ANSWER), encoding="utf-8")
    return directory


def fake_env(fixtures: Path) -> dict[str, str]:
    return {"LLM_PROVIDER": "fake", "FAKE_LLM_FIXTURES": str(fixtures)}


def run_main(smoke: ModuleType, argv: list[str], env: dict[str, str], **kwargs: Any) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = smoke.main(argv, env=env, stdout=out, stderr=err, **kwargs)
    return code, out.getvalue(), err.getvalue()


# --------------------------------------------------------------------------- arguments


def test_defaults_are_fast_tier_and_resize_on(smoke: ModuleType) -> None:
    args = smoke.parse_args(["photo.jpg"])
    assert args.image == Path("photo.jpg")
    assert args.tier is LlmTier.fast
    assert args.resize is True


def test_tier_and_no_resize_flags(smoke: ModuleType) -> None:
    args = smoke.parse_args(["photo.jpg", "--tier", "strong", "--no-resize"])
    assert args.tier is LlmTier.strong
    assert args.resize is False
    assert smoke.parse_args(["--no-resize", "photo.jpg", "--tier", "fast"]).tier is LlmTier.fast


@pytest.mark.parametrize("argv", [[], ["a.jpg", "b.jpg"], ["a.jpg", "--tier", "medium"], ["a.jpg", "--bogus"]])
def test_bad_arguments_exit_with_code_2(smoke: ModuleType, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as info:
        smoke.parse_args(argv)
    assert info.value.code == 2


def test_help_exits_with_zero(smoke: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        smoke.parse_args(["--help"])
    assert info.value.code == 0
    assert "--tier" in capsys.readouterr().out


# --------------------------------------------------------------------------- image preparation


def test_estimated_tokens_follow_the_plan_formula(smoke: ModuleType) -> None:
    assert smoke.estimate_image_tokens(1024, 768) == 1036
    assert smoke.estimate_image_tokens(1, 1) == 1
    assert smoke.estimate_image_tokens(29, 28) == 2


def test_a_big_landscape_photo_is_fitted_into_1024_by_768(smoke: ModuleType, tmp_path: Path) -> None:
    prepared = smoke.prepare_image(make_image(tmp_path / "big.jpg", (4000, 3000)))
    assert prepared.original_size == (4000, 3000)
    assert prepared.sent_size == (1024, 768)
    assert prepared.resized is True
    assert prepared.estimated_tokens == 1036
    assert prepared.image.media_type == "image/jpeg"
    data = base64.b64decode(prepared.image.data_b64)
    assert "\n" not in prepared.image.data_b64
    assert len(data) == prepared.sent_bytes
    with Image.open(io.BytesIO(data)) as sent:
        assert sent.format == "JPEG"
        assert sent.size == (1024, 768)


def test_the_aspect_ratio_is_kept_inside_the_frame(smoke: ModuleType, tmp_path: Path) -> None:
    portrait = smoke.prepare_image(make_image(tmp_path / "portrait.jpg", (3000, 4000)))
    assert portrait.sent_size == (576, 768)
    wide = smoke.prepare_image(make_image(tmp_path / "wide.png", (3000, 1000), fmt="PNG"))
    assert wide.sent_size == (1024, 341)


def test_a_small_image_is_never_upscaled(smoke: ModuleType, tmp_path: Path) -> None:
    prepared = smoke.prepare_image(make_image(tmp_path / "small.jpg", (640, 480)))
    assert prepared.sent_size == (640, 480)
    assert prepared.resized is False


def test_no_resize_keeps_the_original_dimensions(smoke: ModuleType, tmp_path: Path) -> None:
    prepared = smoke.prepare_image(make_image(tmp_path / "big.jpg", (2000, 1500)), resize=False)
    assert prepared.sent_size == prepared.original_size == (2000, 1500)
    assert prepared.resized is False
    assert prepared.estimated_tokens == 72 * 54


def test_the_jpeg_is_encoded_at_quality_85(smoke: ModuleType, tmp_path: Path) -> None:
    prepared = smoke.prepare_image(make_image(tmp_path / "photo.jpg", (800, 600)))
    with Image.open(io.BytesIO(base64.b64decode(prepared.image.data_b64))) as sent:
        # the first luminance quantisation entry is 5 at quality 85 (8 at 75, 2 at 95)
        assert sent.quantization[0][0] == 5
    assert smoke.JPEG_QUALITY == 85
    assert smoke.MAX_FRAME == (1024, 768)


def test_png_with_transparency_is_converted_to_jpeg(smoke: ModuleType, tmp_path: Path) -> None:
    prepared = smoke.prepare_image(make_image(tmp_path / "alpha.png", (300, 200), mode="RGBA", fmt="PNG"))
    assert prepared.image.media_type == "image/jpeg"
    with Image.open(io.BytesIO(base64.b64decode(prepared.image.data_b64))) as sent:
        assert (sent.format, sent.mode) == ("JPEG", "RGB")


def test_exif_rotation_is_applied_like_a_camera_preview(smoke: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "rotated.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways, to be shown rotated by 90 degrees
    Image.new("RGB", (200, 100), (10, 20, 30)).save(path, exif=exif)
    prepared = smoke.prepare_image(path)
    assert prepared.original_size == (100, 200)
    assert prepared.sent_size == (100, 200)


def test_unreadable_inputs_raise_a_smoke_input_error(smoke: ModuleType, tmp_path: Path) -> None:
    text = tmp_path / "notes.jpg"
    text.write_text("this is not an image", encoding="utf-8")
    for bad in (text, tmp_path / "missing.jpg", tmp_path):
        with pytest.raises(smoke.SmokeInputError):
            smoke.prepare_image(bad)


def test_an_image_over_the_api_limit_is_refused_before_any_call(
    smoke: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    noise = Image.frombytes("RGB", (300, 300), os.urandom(300 * 300 * 3))
    path = tmp_path / "noise.png"
    noise.save(path)
    monkeypatch.setattr(smoke, "MAX_IMAGE_BYTES", 10_000)
    with pytest.raises(smoke.SmokeInputError, match="limit"):
        smoke.prepare_image(path)


# --------------------------------------------------------------------------- redaction


def test_redact_hides_every_secret_and_ignores_blanks(smoke: ModuleType) -> None:
    text = "bad key dummy-key-SECRET-1 and dummy-key-SECRET-2 and dummy-key-SECRET-1 again"
    cleaned = smoke.redact(text, ["dummy-key-SECRET-1", "dummy-key-SECRET-2", "", None])
    assert "SECRET" not in cleaned
    assert cleaned.count("***") == 3
    assert smoke.redact("nothing here", [""]) == "nothing here"


# --------------------------------------------------------------------------- main: success


def test_a_run_prints_answer_options_tokens_latency_and_cost(
    smoke: ModuleType, tmp_path: Path, fixtures_dir: Path
) -> None:
    image = make_image(tmp_path / "hand.jpg", (4000, 3000))
    code, out, err = run_main(smoke, [str(image)], fake_env(fixtures_dir))
    assert code == 0
    assert err == ""
    report = json.loads(out)
    assert report["answer"] == ANSWER
    request = report["request"]
    assert request["provider"] == "fake"
    assert request["task"] == "check_beat"
    assert request["tier"] == "fast"
    assert request["model"] == "fake-fast"
    assert request["max_output_tokens"] == 1024
    assert request["timeout_s"] == 10.0
    assert request["image"] == {
        "file": "hand.jpg",
        "resized": True,
        "original_size": [4000, 3000],
        "sent_size": [1024, 768],
        "sent_bytes": request["image"]["sent_bytes"],
        "estimated_tokens": 1036,
    }
    assert request["image"]["sent_bytes"] > 0
    usage = report["usage"]
    assert usage["attempts"] == 1
    assert (usage["input_tokens"], usage["output_tokens"]) == (100, 20)
    assert usage["latency_ms"] >= 0
    assert usage["cost_usd_micros"] == 0
    assert usage["cost_usd"] == 0.0


def test_the_tier_flag_selects_the_strong_model(smoke: ModuleType, tmp_path: Path, fixtures_dir: Path) -> None:
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, _ = run_main(smoke, [str(image), "--tier", "strong"], fake_env(fixtures_dir))
    assert code == 0
    request = json.loads(out)["request"]
    assert (request["tier"], request["model"], request["timeout_s"]) == ("strong", "fake-strong", 45.0)


def test_no_resize_is_reported_and_the_original_size_is_sent(
    smoke: ModuleType, tmp_path: Path, fixtures_dir: Path
) -> None:
    image = make_image(tmp_path / "hand.jpg", (2000, 1500))
    code, out, _ = run_main(smoke, [str(image), "--no-resize"], fake_env(fixtures_dir))
    assert code == 0
    sent = json.loads(out)["request"]["image"]
    assert sent["resized"] is False
    assert sent["sent_size"] == [2000, 1500]


def test_the_request_section_comes_from_the_adapter_when_it_has_one(smoke: ModuleType, tmp_path: Path) -> None:
    from app.llm.anthropic_client import AnthropicClient
    from tests.llm.fake_sdk import FakeSDK, message

    sdk = FakeSDK([message(json.dumps(ANSWER), input_tokens=1500, output_tokens=200)])
    client = AnthropicClient(client=sdk, strong_fallbacks="default")  # type: ignore[arg-type]
    runner, _ = build_runner(client)
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, _ = run_main(smoke, [str(image)], {}, build_runner=lambda env: runner)
    assert code == 0
    report = json.loads(out)
    request = report["request"]
    assert request["provider"] == "anthropic"
    assert request["model"] == HAIKU
    assert request["effort"] == "low"
    assert request["thinking"] == "disabled"
    assert request["fallbacks"] == "off"
    assert request["endpoint"] == "messages.create"
    assert report["usage"]["cost_usd_micros"] == 250
    assert report["usage"]["cost_usd"] == 0.00025
    sent = sdk.calls[0].kwargs
    assert sent["messages"][0]["content"][0]["type"] == "image"
    assert sent["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


def test_the_strong_flag_reaches_the_beta_endpoint_when_fallbacks_are_on(smoke: ModuleType, tmp_path: Path) -> None:
    from app.llm.anthropic_client import AnthropicClient
    from tests.llm.fake_sdk import FakeSDK, message

    sdk = FakeSDK([message(json.dumps(ANSWER), beta=True, model=SONNET)])
    client = AnthropicClient(client=sdk, strong_fallbacks="default")  # type: ignore[arg-type]
    runner, _ = build_runner(client)
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, _ = run_main(smoke, [str(image), "--tier", "strong"], {}, build_runner=lambda env: runner)
    assert code == 0
    request = json.loads(out)["request"]
    assert (request["endpoint"], request["fallbacks"], request["model"]) == ("beta.messages.create", "default", SONNET)
    assert "thinking" in request


# --------------------------------------------------------------------------- main: failures


def test_an_llm_error_exits_with_1_and_prints_the_code(smoke: ModuleType, tmp_path: Path) -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeTimeout(), FakeTimeout()]})
    runner, _ = build_runner(fake)
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, err = run_main(smoke, [str(image)], {}, build_runner=lambda env: runner)
    assert code == 1
    assert "llm_timeout" in err
    assert out == ""
    assert "3 attempts" in err


def test_an_llm_error_raised_by_the_call_itself_is_exit_1_not_2(
    smoke: ModuleType, tmp_path: Path, fixtures_dir: Path
) -> None:
    (fixtures_dir / "check_beat.json").unlink()  # the fake then reports llm_config when it is called
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, _, err = run_main(smoke, [str(image)], fake_env(fixtures_dir))
    assert code == 1
    assert "llm_config" in err


def test_bad_output_twice_is_exit_1_with_the_cost_of_the_attempts_in_the_message(
    smoke: ModuleType, tmp_path: Path, fixtures_dir: Path
) -> None:
    (fixtures_dir / "check_beat.json").write_text(json.dumps({"hand_visible": "maybe"}), encoding="utf-8")
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, _, err = run_main(smoke, [str(image)], fake_env(fixtures_dir))
    assert code == 1
    assert "llm_bad_output" in err
    assert "2 attempts" in err


def test_missing_configuration_exits_with_2_before_any_call(smoke: ModuleType, tmp_path: Path) -> None:
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, err = run_main(smoke, [str(image)], {})
    assert code == 2
    assert out == ""
    assert "LLM_PROVIDER" in err


def test_the_anthropic_provider_without_a_key_exits_with_2(smoke: ModuleType, tmp_path: Path) -> None:
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    env = {"LLM_PROVIDER": "anthropic", "LLM_FAST_MODEL": HAIKU, "LLM_STRONG_MODEL": SONNET}
    code, _, err = run_main(smoke, [str(image)], env)
    assert code == 2
    assert "TK_ANTHROPIC_API_KEY" in err


def test_a_custom_headers_variable_in_the_environment_exits_with_2_and_is_not_echoed(
    smoke: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-api-key: AMBIENT-KEY-6643")
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    env = {
        "LLM_PROVIDER": "anthropic",
        "LLM_FAST_MODEL": HAIKU,
        "LLM_STRONG_MODEL": SONNET,
        "TK_ANTHROPIC_API_KEY": "dummy-key-test",
    }
    code, out, err = run_main(smoke, [str(image)], env)
    assert code == 2
    assert out == ""
    assert "ANTHROPIC_CUSTOM_HEADERS" in err
    assert "AMBIENT" not in err


def test_an_unreadable_image_exits_with_2(smoke: ModuleType, tmp_path: Path, fixtures_dir: Path) -> None:
    code, out, err = run_main(smoke, [str(tmp_path / "missing.jpg")], fake_env(fixtures_dir))
    assert code == 2
    assert out == ""
    assert "missing.jpg" in err


def test_bad_arguments_exit_with_2_through_main(smoke: ModuleType, fixtures_dir: Path) -> None:
    code, out, _ = run_main(smoke, ["--tier", "medium", "x.jpg"], fake_env(fixtures_dir))
    assert code == 2
    assert out == ""


def test_the_key_never_appears_in_any_output(smoke: ModuleType, tmp_path: Path) -> None:
    secret = "dummy-key-api03-THIS-MUST-NOT-LEAK"
    leaky = LLMConfigError(f"authentication failed for key {secret}")
    from tests.llm.helpers import ScriptedClient

    runner, _ = build_runner(ScriptedClient([leaky]))
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, out, err = run_main(smoke, [str(image)], {"TK_ANTHROPIC_API_KEY": secret}, build_runner=lambda env: runner)
    assert code == 1
    assert secret not in out + err
    assert "***" in err


def test_error_messages_are_printed_as_ascii_so_a_legacy_console_cannot_crash(
    smoke: ModuleType, tmp_path: Path
) -> None:
    from app.llm.errors import LLMBadRequestError
    from tests.llm.helpers import ScriptedClient

    runner, _ = build_runner(ScriptedClient([LLMBadRequestError("không hợp lệ")]))
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    code, _, err = run_main(smoke, [str(image)], {}, build_runner=lambda env: runner)
    assert code == 1
    assert err.isascii()
    assert "llm_bad_request" in err


def test_the_default_builder_is_the_real_factory(smoke: ModuleType) -> None:
    assert smoke.build_llm_runner is build_llm_runner
    assert isinstance(build_llm_runner({"LLM_PROVIDER": "fake"}), LLMRunner)


# --------------------------------------------------------------------------- the documented command line


def clean_env(**extra: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("LLM_", "TK_", "ANTHROPIC_", "FAKE_LLM_"))
    }
    env.update(extra)
    return env


def test_the_script_runs_as_a_program_from_any_directory(tmp_path: Path, fixtures_dir: Path) -> None:
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    env = clean_env(LLM_PROVIDER="fake", FAKE_LLM_FIXTURES=str(fixtures_dir))
    done = subprocess.run(
        [sys.executable, str(SCRIPT), str(image), "--tier", "strong"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["answer"] == ANSWER


def test_the_program_exits_with_2_on_bad_input_and_1_on_an_llm_error(tmp_path: Path, fixtures_dir: Path) -> None:
    image = make_image(tmp_path / "hand.jpg", (800, 600))
    base = [sys.executable, str(SCRIPT)]
    bad_args = subprocess.run(
        base + ["--tier", "nope", str(image)], capture_output=True, text=True, env=clean_env(), timeout=60, check=False
    )
    assert bad_args.returncode == 2
    (fixtures_dir / "check_beat.json").unlink()
    env = clean_env(LLM_PROVIDER="fake", FAKE_LLM_FIXTURES=str(fixtures_dir))
    llm_error = subprocess.run(base + [str(image)], capture_output=True, text=True, env=env, timeout=60, check=False)
    assert llm_error.returncode == 1
    assert "llm_config" in llm_error.stderr


def test_help_works_without_any_configuration() -> None:
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        env=clean_env(),
        timeout=60,
        check=False,
    )
    assert done.returncode == 0
    assert "--no-resize" in done.stdout
