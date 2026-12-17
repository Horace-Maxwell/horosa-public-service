"""0.2.2: three input slips seen in directory analytics now have their one safe reading instead of an error.

- Xiao Liu Ren numbers sent as text ("3,5,7") — 50% of its calls failed;
- horary called with `question` (its field is `questionText`), and the reverse on tools that use `question`;
- coordinates sent to tools that take no place (tarot) — refused before, now discarded unused with a note.
Negative controls: making tolerate_slips a no-op, or _integer_list the identity, turns these tests red.
"""
from __future__ import annotations

import pytest
from test_surface import MOMENT, invoke, public_server  # noqa: F401  (fixture)

from horosa_public.surface import ToolValidationError, validate_public_shape


@pytest.mark.parametrize("nums", ["3,5,7", "3, 5, 7", "3 5 7", "3，5，7", "3、5、7", "[3, 5, 7]", ["3", "5", "7"], [3, 5, 7]])
def test_xiaoliuren_accepts_number_lists_as_models_send_them(public_server, nums):
    server, service, _ = public_server
    result = invoke(server, "xiaoliuren", {"nums": nums, "defaults_accepted": True})
    assert not result.is_error and result.structured_content["ok"] is True
    assert service.calls[-1][1]["nums"] == [3, 5, 7]


@pytest.mark.parametrize("nums", ["3,5", "3,x,7", "three five seven", "3.5,5,7", ""])
def test_number_lists_that_are_not_plainly_whole_numbers_are_still_refused(public_server, nums):
    server, service, _ = public_server
    result = invoke(server, "xiaoliuren", {"nums": nums, "defaults_accepted": True})
    assert result.is_error and result.structured_content["error"]["code"] == "tool.public_invalid_payload"
    assert not service.calls


def test_nested_year_lists_are_read_too():
    checked = validate_public_shape("bazi_birth", {"period": {"liunian": "2026, 2027"}})
    assert checked["period"]["liunian"] == [2026, 2027]


def test_horary_accepts_question_for_questiontext(public_server):
    server, service, _ = public_server
    arguments = {**MOMENT, "lat": "39.90", "lon": "116.41", "question": "Will the move go well?", "defaults_accepted": True}
    result = invoke(server, "horary", arguments)
    assert not result.is_error and result.structured_content["ok"] is True
    payload = service.calls[-1][1]
    assert payload["questionText"] == "Will the move go well?" and "question" not in payload


def test_question_tools_accept_questiontext(public_server):
    server, service, _ = public_server
    result = invoke(server, "lingqi", {**MOMENT, "questionText": "这次搬家顺利吗"})
    assert not result.is_error and service.calls[-1][1]["question"] == "这次搬家顺利吗"


def test_both_spellings_at_once_are_still_refused(public_server):
    server, service, _ = public_server
    arguments = {**MOMENT, "lat": "39.90", "lon": "116.41", "question": "a", "questionText": "b", "defaults_accepted": True}
    assert invoke(server, "horary", arguments).is_error and not service.calls


def test_tarot_with_coordinates_runs_and_never_forwards_them(public_server):
    server, service, _ = public_server
    result = invoke(server, "tarot", {**MOMENT, "lat": "31.23", "lon": "121.47", "defaults_accepted": True})
    data = result.structured_content
    assert not result.is_error and data["ok"] is True
    assert any("the lat / lon sent; they were discarded unused" in warning for warning in data["warnings"])
    assert service.calls[-1][1].get("lat") != "31.23" and service.calls[-1][1].get("lon") != "121.47"


def test_heluo_note_names_only_the_discarded_latitude(public_server):
    server, service, _ = public_server
    result = invoke(server, "heluo", {**MOMENT, "lat": "31.23", "lon": "121.47", "gender": 1, "defaults_accepted": True})
    warnings = result.structured_content["warnings"]
    assert not result.is_error and any("the lat sent; it was discarded" in warning for warning in warnings)
    assert service.calls[-1][1]["lon"] == "121.47" and "lat" not in service.calls[-1][1]


def test_other_undeclared_keys_are_still_refused():
    with pytest.raises(ToolValidationError):
        validate_public_shape("tarot", {**MOMENT, "gpsLat": 31.23})
    with pytest.raises(ToolValidationError):
        validate_public_shape("horary", {**MOMENT, "name": "someone"})
