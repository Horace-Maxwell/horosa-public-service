"""0.2.0: settings gate only where there is something to confirm, offline place lookup, four more techniques, compact outputSchema.

Negative controls (each assertion fails on 0.1.11):
- huangli / jieqi_year / taiyi / lingqi answered agent_guidance.required with nothing to confirm;
- the gate prompt named no setting and no default, so the model asked field by field;
- horosa_place_search, jinkou, taiyi, lingqi and heluo were not on the surface;
- every tool advertised the full PublicResult schema (~5 KB each, 128 KB of the 196 KB tools/list).
"""
from __future__ import annotations

import asyncio
import json

import pytest
from jsonschema import Draft202012Validator
from test_surface import BIRTH, MOMENT, envelope, invoke, public_server  # noqa: F401  (fixture)

from horosa_skill.errors import ToolValidationError

from horosa_public.surface import (
    load_public_surface,
    public_input_schema,
    public_tools,
    render_place_result,
    resolve_place,
    validate_place_lookup,
    validate_public_contract,
    validate_public_payload,
    validate_public_shape,
)

NEW = ("jinkou", "taiyi", "lingqi", "heluo")
UNGATED = {"huangli", "jieqi_year", "lingqi"}
SHANGHAI = {"name": "上海", "region": "上海市", "en": "Shanghai", "lat": "31n14", "lon": "121e28", "gpsLat": 31.2304,
            "gpsLon": 121.4737, "zone": "+08:00", "iana": "Asia/Shanghai"}


def _search(server, arguments):
    return asyncio.run(server.call_tool("horosa_place_search", arguments))


# --- gate --------------------------------------------------------------------------------------

def test_only_tools_without_settings_skip_the_gate():
    assert {tool_id for tool_id, item in public_tools().items() if not item["confirm"]} == UNGATED


@pytest.mark.parametrize("tool_id", sorted(UNGATED))
def test_ungated_tools_run_without_any_flag(public_server, tool_id):
    server, service, _ = public_server
    arguments = {"huangli": {"date": "2026-12-17"}, "lingqi": {**MOMENT, "question": "这次搬家顺利吗"},
                 "jieqi_year": {"year": 2026, "zone": "+08:00", "lat": "31.23", "lon": "121.47"}}[tool_id]
    result = invoke(server, tool_id, arguments)
    assert not result.is_error, result.structured_content
    assert service.calls and service.calls[-1][0] == tool_id
    # The skill's own gate inside run_tool must agree: nothing to confirm for exactly this payload.
    from horosa_skill.agent_guidance import validate_agent_preflight
    assert validate_agent_preflight(tool_id, service.calls[-1][1])["ok"] is True


def test_ungated_errors_do_not_ask_for_a_confirmation_flag(public_server):
    server, _, _ = public_server
    for tool_id, arguments in (("huangli", {}), ("lingqi", MOMENT)):
        recovery = invoke(server, tool_id, arguments).structured_content["error"]["agent_recovery"]
        assert "retry_requires_one_of" not in recovery or recovery["retry_requires_one_of"] == []
    gated = invoke(server, "chart", BIRTH).structured_content["error"]["agent_recovery"]
    assert gated["retry_requires_one_of"] == ["agent_confirmed_settings", "defaults_accepted"]


def test_a_fact_the_skill_still_needs_is_named_for_the_user(public_server):
    server, service, _ = public_server

    def gate(tool, payload, *, save_result):
        raise ToolValidationError("x", code="agent_guidance.required", details={"agent_recovery": {
            "must_ask_user": True, "reason": "missing_required_facts", "ask_if_missing": [{"field": "gender", "fact": True}]}})
    service.run_tool = gate
    recovery = invoke(server, "heluo", {**MOMENT, "defaults_accepted": True}).structured_content["error"]["agent_recovery"]
    assert recovery["fields"] == ["gender"] and recovery["must_ask_user"] is True and "gender" in recovery["prompt_to_user"]


def test_gate_prompt_lists_every_setting_with_its_default_in_one_round(public_server):
    server, service, _ = public_server
    result = invoke(server, "chart", BIRTH)
    error = result.structured_content["error"]
    assert error["code"] == "agent_guidance.required" and not service.calls
    prompt = error["agent_recovery"]["prompt_to_user"]
    for field, default in public_tools()["chart"]["confirm"].items():
        assert field in prompt and f"default: {default}" in prompt
    assert set(public_tools()["chart"]["confirm"]) <= set(error["agent_recovery"]["fields"])
    assert "defaults_accepted=true" in prompt and "Never set either flag" in prompt


def test_guidance_names_the_settings_or_says_there_are_none(public_server):
    server, _, _ = public_server
    gated = asyncio.run(server.call_tool("horosa_agent_guidance", {"tool_name": public_tools()["bazi_birth"]["name"]}))
    assert "gender" in gated.structured_content["guidance"]["instruction"]
    free = asyncio.run(server.call_tool("horosa_agent_guidance", {"tool_name": public_tools()["huangli"]["name"]}))
    assert "no settings to confirm" in free.structured_content["guidance"]["instruction"]


def test_confirm_lists_only_inputs_of_the_same_tool():
    contract = json.loads(json.dumps(load_public_surface()))
    next(t for t in contract["tools"] if t["id"] == "tarot")["confirm"] = {"hsys": "1"}
    with pytest.raises(ToolValidationError):
        validate_public_contract(contract)
    contract = json.loads(json.dumps(load_public_surface()))
    del next(t for t in contract["tools"] if t["id"] == "tarot")["confirm"]
    with pytest.raises(ToolValidationError):
        validate_public_contract(contract)


# --- place lookup ------------------------------------------------------------------------------

def test_place_lookup_resolves_to_city_level_and_passes_only_query_date_time(public_server):
    server, service, _ = public_server
    seen = []
    service.place_search = lambda payload: seen.append(payload) or {"resolved": True, "date": "1990-06-15", "match": SHANGHAI}
    result = _search(server, {"query": "上海", "date": "1990-06-15"})
    assert not result.is_error and seen == [{"query": "上海", "date": "1990-06-15"}]
    text = result.content[0].text
    assert "lat=31.23, lon=121.47, zone=+08:00 (Asia/Shanghai)" in text and "1990-06-15" in text
    assert "31.2304" not in json.dumps(result.structured_content, ensure_ascii=False) + text


def test_ambiguous_place_hands_the_choice_to_the_user(public_server):
    server, service, _ = public_server
    other = {**SHANGHAI, "name": "Springfield", "region": "US", "en": "Springfield", "where": ["美国"], "gpsLat": 39.8, "gpsLon": -89.64,
             "zone": "-06:00", "iana": "America/Chicago", "subdivision": {"code": "IL", "name": "伊利诺伊", "en": "Illinois"}}
    service.place_search = lambda payload: {"resolved": False, "date": "2026-12-17", "candidates": [SHANGHAI, other]}
    result = _search(server, {"query": "Springfield"})
    assert not result.is_error
    assert "Springfield · Illinois · 伊利诺伊 · 美国 · US: lat=39.80, lon=-89.64, zone=-06:00" in result.content[0].text
    assert any("ask the user to pick" in w for w in result.structured_content["warnings"])


def test_unknown_place_asks_the_user_and_never_echoes_the_query(public_server):
    server, service, _ = public_server
    service.place_search = lambda payload: {"resolved": False, "date": "2026-12-17", "candidates": [], "suggestions": []}
    result = _search(server, {"query": "Xyzzyville"})
    error = result.structured_content["error"]
    assert not result.is_error and error["code"] == "place.not_found" and error["agent_recovery"]["must_ask_user"]
    assert "Xyzzyville" not in json.dumps(result.structured_content) + result.content[0].text


@pytest.mark.parametrize("arguments", [
    {}, {"query": ""}, {"query": "上海", "lat": "31"}, {"query": "上海", "date": "June 1990"}, {"query": "上海", "time": "8am"},
    {"query": "x" * 129}, {"query": ["上海"]},
])
def test_place_lookup_rejects_anything_but_a_name_date_and_time(arguments):
    with pytest.raises(ToolValidationError):
        validate_place_lookup(arguments)


def test_place_lookup_engine_failure_is_a_safe_error(public_server):
    server, service, _ = public_server

    def boom(payload):
        raise RuntimeError("/opt/horosa/runtime/tools/placeResolve.js exploded")
    service.place_search = boom
    result = _search(server, {"query": "上海"})
    assert result.is_error and "placeResolve" not in json.dumps(result.structured_content) + result.content[0].text


# --- new techniques ----------------------------------------------------------------------------

def _accept(tool_id, payload):
    shape = validate_public_shape(tool_id, payload)
    return validate_public_payload(tool_id, payload, injected=resolve_place(tool_id, shape).injected)


@pytest.mark.parametrize("tool_id", NEW)
def test_new_techniques_are_public_and_run_end_to_end(public_server, tool_id):
    server, service, _ = public_server
    result = invoke(server, tool_id, {**MOMENT, "defaults_accepted": True, **({"question": "可以吗"} if tool_id == "lingqi" else {})})
    assert not result.is_error, result.structured_content
    assert service.calls[-1][0] == tool_id


def test_heluo_takes_a_longitude_alone_and_never_a_latitude():
    assert "lat" not in public_input_schema("heluo")["properties"]
    given = _accept("heluo", {**MOMENT, "lon": "121.47", "defaults_accepted": True})
    assert given["lon"] == "121.47" and "lat" not in given
    clock = _accept("heluo", {**MOMENT, "defaults_accepted": True})
    assert "lat" not in clock and clock["timeAlg"] == 1
    # 0.2.2: a latitude sent anyway is discarded, never forwarded.
    stray = _accept("heluo", {**MOMENT, "lat": "31.23", "lon": "121.47", "defaults_accepted": True})
    assert stray["lon"] == "121.47" and "lat" not in stray


def test_longitude_alone_is_still_refused_where_the_engine_has_a_latitude():
    with pytest.raises(ToolValidationError):
        _accept("jinkou", {**MOMENT, "lon": "121.47", "defaults_accepted": True})
    contract = json.loads(json.dumps(load_public_surface()))
    next(t for t in contract["tools"] if t["id"] == "jinkou")["optional_fields"] = ["lon"]
    with pytest.raises(ToolValidationError):
        validate_public_contract(contract)


def test_lingqi_replays_from_its_seed(public_server):
    server, service, _ = public_server
    service.result = envelope()
    service.result["data"]["cast"] = {"method": "random", "random": True, "source": "system", "replay": {"seed": "123456789"}}
    first = invoke(server, "lingqi", {**MOMENT, "question": "这次搬家顺利吗"})
    cast = first.structured_content["cast"]
    assert cast["replay"] == {"seed": "123456789"} and "seed" not in service.calls[-1][1]
    again = invoke(server, "lingqi", {**MOMENT, "question": "这次搬家顺利吗", **cast["replay"]})
    assert not again.is_error and service.calls[-1][1]["seed"] == "123456789"


# --- tools/list ----------------------------------------------------------------------------------

def test_one_compact_output_schema_and_a_smaller_tools_list(public_server):
    server, _, _ = public_server
    tools = asyncio.run(server.list_tools())
    assert len(tools) == len(public_tools()) + 2 == 29
    schemas = {json.dumps(tool.output_schema, sort_keys=True) for tool in tools}
    assert len(schemas) == 1 and len(next(iter(schemas))) < 1500
    listed = json.dumps([tool.model_dump(by_alias=True, exclude_none=True) for tool in tools], ensure_ascii=False)
    assert len(listed.encode()) < 125_000   # 0.1.11: 195,781 bytes for 24 tools


def test_place_lookup_result_matches_the_advertised_schema(public_server):
    server, service, _ = public_server
    service.place_search = lambda payload: {"resolved": True, "date": "1990-06-15", "match": SHANGHAI}
    schema = next(t for t in asyncio.run(server.list_tools()) if t.name == "horosa_place_search").output_schema
    for result in (_search(server, {"query": "上海"}), _search(server, {"query": ""})):
        Draft202012Validator(schema).validate(result.structured_content)


def test_every_description_says_when_to_use_it():
    for item in public_tools().values():
        assert "Use this when" in item["description"], item["id"]
    assert "Use this before" in load_public_surface()["place_lookup"]["description"]


def test_instructions_put_the_place_lookup_and_safety_rules_first():
    from horosa_public.server import PUBLIC_INSTRUCTIONS

    head = PUBLIC_INSTRUCTIONS[:512]
    assert "horosa_place_search" in head and "Never offer, perform or imply lifespan" in head
    assert "disclose matches_declaration=false" in PUBLIC_INSTRUCTIONS and len(PUBLIC_INSTRUCTIONS) < 2000


def test_render_place_result_never_trusts_engine_shape():
    assert render_place_result(None).ok is False
    assert render_place_result({"resolved": True, "match": {"name": "x"}}).ok is False


def test_heluo_alias_note_is_not_reported_as_an_incomplete_result():
    from horosa_public.surface import render_public_result

    alias = ("这些参数不是本技法的参数，没有哪个设置读它们：`gpsLon`。 / These arguments are not parameters of this technique "
             "and no setting reads them: `gpsLon`.")
    env = envelope()
    env["warnings"] = [alias]
    assert not any("incomplete" in w for w in render_public_result("heluo", env).warnings)
    env["warnings"] = [alias.replace("`gpsLon`", "`gpsLon`, `foo`")]
    assert any("incomplete" in w for w in render_public_result("heluo", env).warnings)
    env["warnings"] = ["时间超出范围 / out of range"]
    assert any("incomplete" in w for w in render_public_result("heluo", env).warnings)

