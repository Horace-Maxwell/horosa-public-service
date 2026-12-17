"""0.1.10: response shape, input coercion and input-error guidance.

Why the old checks did not catch these (measured on the live 0.1.9, 2026-12-14):
- content was the structured result dumped as JSON, so every section reached the model twice; the natal chart
  hit the 64 KiB cap and its trailing sections were cut. The old tests asserted content == structuredContent.
- `year: 2026` (a number, as models send it) was refused for the solar-terms tool, and every input error told
  the model to ask the user for birthplace and timezone, whatever the actual field was.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from horosa_public.config import PublicConfig
from horosa_public.server import create_public_mcp_server
from horosa_public.surface import (
    load_public_surface, public_result_size, public_structured, public_text, public_tools,
    render_public_result, validate_public_shape,
)

from test_surface import BIRTH, FakeService

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def public_server(tmp_path, monkeypatch):
    monkeypatch.setenv("HOROSA_SERVER_ROOT", "http://127.0.0.1:9")
    monkeypatch.setenv("HOROSA_CHART_SERVER_ROOT", "http://127.0.0.1:9")
    config = PublicConfig.from_env(no_store_dir=tmp_path / "no-store")
    service = FakeService(config.settings)
    server = create_public_mcp_server(service, config)
    yield server, service
    server._public_pool.close()


def call(server, tool_id, arguments):
    return asyncio.run(server.call_tool(public_tools()[tool_id]["name"], arguments))


def _chart_fixture_result():
    sample = next(item for item in load_public_surface()["output_measurement"]["samples"] if item["tool"] == "chart")
    text = (ROOT / sample["fixture"]).read_text(encoding="utf-8")
    return render_public_result("chart", {"ok": True, "data": {"export_snapshot": {"export_text": text}}})


# --- response shape -----------------------------------------------------------------------------

def test_each_section_body_reaches_the_model_once_as_readable_text(public_server):
    server, _ = public_server
    result = call(server, "chart", {**BIRTH, "defaults_accepted": True})
    assert not result.is_error
    text = result.content[0].text
    assert text.startswith("# Horosa 星阙 · 星盘 (horosa_astro_chart)") and "## 行星\n太阳：白羊座" in text
    assert "计算设置 / Settings used: 分宫制 hsys=1" in text
    wire = result.model_dump_json(by_alias=True)
    assert wire.count("太阳：白羊座") == 1  # 0.1.9: twice (JSON text copy + structured copy)
    assert "sections" not in result.structured_content


def test_structured_copy_drops_unknown_card_fields(public_server):
    server, service = public_server
    card = service.result["data"]["technique_card"]
    card["compute"] = {"measured": {}, "declared_engines": []}
    card["sections"] = {}
    card["versions"] = {"skill": "0.55.0"}
    result = call(server, "chart", {**BIRTH, "defaults_accepted": True})
    published = result.structured_content["technique_card"]
    for key in ("engines", "declared_engines", "declared_class", "matches_declaration", "contract_clean"):
        assert key not in published
    assert published["versions"] == {"skill": "0.55.0"}
    assert None not in result.structured_content.values()


def test_recorded_natal_chart_fits_without_truncation():
    result = _chart_fixture_result()
    assert not any("截断" in warning for warning in result.warnings)
    size = public_result_size(result)
    # 0.1.9 measured this sample at 64308 of 65536 bytes; the same sections now take about half.
    assert size < load_public_surface()["limits"]["max_output_bytes"] // 2 + 1024
    assert all(section.text in public_text(result) for section in result.sections)
    assert "sections" not in json.dumps(public_structured(result))


def test_errors_and_guidance_are_readable_too(public_server):
    server, _ = public_server
    missing = call(server, "chart", {"defaults_accepted": True})
    # 0.2.1: missing information is a question for the user, not a tool error.
    assert not missing.is_error and "未完成 / Not completed (tool.public_invalid_payload)" in missing.content[0].text
    guidance = asyncio.run(server.call_tool("horosa_agent_guidance", {"tool_name": "horosa_cn_bazi_birth"}))
    assert "horosa_cn_bazi_birth settings:" in guidance.content[0].text and "- date (required):" in guidance.content[0].text


# --- input coercion -----------------------------------------------------------------------------

def test_numbers_and_integer_text_are_accepted_for_their_declared_types():
    checked = validate_public_shape("jieqi_year", {"year": 2026, "zone": "+08:00", "lat": "31n14", "lon": "121e28"})
    assert checked["year"] == "2026"
    checked = validate_public_shape("bazi_birth", {"date": "1990-05-17", "time": "08:30:00", "zone": "+08:00", "gender": "1"})
    assert checked["gender"] == 1


def test_solar_terms_year_as_a_number_runs(public_server):
    server, service = public_server
    result = call(server, "jieqi_year", {"year": 2026, "zone": "+08:00", "lat": "31n14", "lon": "121e28", "defaults_accepted": True})
    assert not result.is_error
    assert service.calls[-1][1]["year"] == "2026"


def test_confirmation_flags_are_never_coerced(public_server):
    server, service = public_server
    for flag in ("true", 1, "1"):
        result = call(server, "chart", {**BIRTH, "defaults_accepted": flag})
        assert result.is_error
    assert service.calls == []


# --- input errors say which field and what to do ------------------------------------------------

def test_missing_inputs_ask_the_user_for_those_fields(public_server):
    server, service = public_server
    result = call(server, "chart", {"date": "1990-06-15", "zone": "+08:00", "lat": "31n13", "lon": "121e28", "defaults_accepted": True})
    recovery = result.structured_content["error"]["agent_recovery"]
    assert recovery["must_ask_user"] is True and recovery["fields"] == ["time"]
    assert "Ask the user for this missing or unrecognizable information" in recovery["prompt_to_user"] and "time — " in recovery["prompt_to_user"]
    assert "birthplace" not in recovery["prompt_to_user"]
    assert service.calls == []


def test_malformed_inputs_are_fixed_without_asking_the_user(public_server):
    server, service = public_server
    result = call(server, "chart", {**BIRTH, "hsys": 99, "defaults_accepted": True})
    recovery = result.structured_content["error"]["agent_recovery"]
    assert recovery["must_ask_user"] is False and recovery["fields"] == ["hsys"]
    assert "wrong format" in recovery["prompt_to_user"] and "hsys — " in recovery["prompt_to_user"]
    assert service.calls == []


def test_a_value_only_the_user_can_resolve_names_that_field(public_server):
    # The skill's normalizer reports fields as objects and asks for an unrecognizable gender; 0.1.9 dropped the field name.
    server, service = public_server
    result = call(server, "bazi_birth", {"date": "1990-05-17", "time": "08:30:00", "zone": "+08:00", "gender": 3, "defaults_accepted": True})
    recovery = result.structured_content["error"]["agent_recovery"]
    assert recovery["must_ask_user"] is True and recovery["fields"] == ["gender"]
    assert "gender — " in recovery["prompt_to_user"] and "birthplace" not in recovery["prompt_to_user"]
    assert "3" not in json.dumps(result.structured_content["error"]["fields"] if "fields" in result.structured_content["error"] else [])
    assert service.calls == []
