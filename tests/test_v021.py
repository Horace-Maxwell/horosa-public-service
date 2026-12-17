"""0.2.1: horary takes the city the user names; replies that only wait on the user are not MCP tool errors.

Directory analytics (90 days to 2026-12-15) showed horary at 100% errors (ChatGPT sent no location hint on any of 46 calls)
and every confirmation round trip counted as a tool error (almanac 40%, Xiao Liu Ren 50%).
Negative controls: on 0.2.0 horary has no lat/lon inputs and every ok=false reply had isError=true.
"""
from __future__ import annotations

import asyncio

import pytest
from test_surface import BIRTH, MOMENT, invoke, public_server  # noqa: F401  (fixture)

from horosa_public.surface import public_input_schema, public_tools


@pytest.mark.parametrize("label, tool_id, arguments, code", [
    ("settings to confirm", "chart", BIRTH, "agent_guidance.required"),
    ("missing information", "chart", {"defaults_accepted": True}, "tool.public_invalid_payload"),
    ("horary without a city", "horary", {**MOMENT, "defaults_accepted": True}, "public.location_unavailable"),
])
def test_replies_that_wait_on_the_user_are_not_tool_errors(public_server, label, tool_id, arguments, code):
    server, service, _ = public_server
    result = invoke(server, tool_id, arguments)
    data = result.structured_content
    assert not result.is_error, label
    assert data["ok"] is False and data["error"]["code"] == code and data["error"]["agent_recovery"]["must_ask_user"] is True
    assert "未完成 / Not completed" in result.content[0].text and not service.calls


def test_unknown_place_name_is_not_a_tool_error(public_server):
    server, service, _ = public_server
    service.place_search = lambda payload: {"resolved": False, "date": "2026-12-17", "candidates": [], "suggestions": []}
    result = asyncio.run(server.call_tool("horosa_place_search", {"query": "Xyzzyville"}))
    assert not result.is_error and result.structured_content["error"]["code"] == "place.not_found"


@pytest.mark.parametrize("label, tool_id, arguments", [
    ("wrong format", "xiaoliuren", {"nums": "three, five, seven", "defaults_accepted": True}),
    ("undeclared key", "tarot", {**MOMENT, "secret_parameter": "x", "defaults_accepted": True}),
])
def test_malformed_calls_stay_tool_errors(public_server, label, tool_id, arguments):
    server, _, _ = public_server
    result = invoke(server, tool_id, arguments)
    assert result.is_error, label


def test_engine_failures_and_bad_guidance_names_stay_tool_errors(public_server):
    server, service, _ = public_server

    def boom(tool, payload, *, save_result):
        raise RuntimeError("backend down")
    service.run_tool = boom
    assert invoke(server, "chart", {**BIRTH, "defaults_accepted": True}).is_error
    assert asyncio.run(server.call_tool("horosa_agent_guidance", {"tool_name": "horosa_tool_run"})).is_error


def test_horary_advertises_the_city_and_runs_with_it(public_server):
    server, service, _ = public_server
    item, schema = public_tools()["horary"], public_input_schema("horary")
    assert item["place"] == "user_optional" and item["client_hint"] is True and item["place_fallback"] == "required"
    assert {"lat", "lon"} <= set(schema["properties"]) and not {"lat", "lon"} & set(schema.get("required", []))
    assert "horosa_place_search" in item["description"] and "device location" in schema["properties"]["lat"]["description"]
    result = invoke(server, "horary", {**MOMENT, "lat": "39.9042", "lon": "116.4074", "defaults_accepted": True})
    assert not result.is_error and result.structured_content["ok"] is True
    assert (service.calls[-1][1]["lat"], service.calls[-1][1]["lon"]) == ("39.90", "116.41")


def test_instructions_allow_the_city_but_never_a_device_location():
    from horosa_public.server import PUBLIC_INSTRUCTIONS

    head = PUBLIC_INSTRUCTIONS[:512]
    assert "Never ask for a precise or device location" in head and "horary city" in head
    assert "current location" not in PUBLIC_INSTRUCTIONS
