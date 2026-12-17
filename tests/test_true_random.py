"""True-random casting through the public surface (skill v0.53.1, Horosa v3.15.0 "random casts are always truly random").

The skill draws Tarot and Six-line casts from the system random source and returns data.cast = {method, random, source, replay}.
The public result must carry the replay recipe, and passing it back unchanged must be an accepted request:
a Tarot record is "tr1-" plus 2688 hex digits (2692 characters), longer than every other public text field allows.
Negative control: before 0.1.9 the public result had no cast field and seed was capped at 2048 characters,
so a stateless client could neither see nor pass back the record; every assertion below fails on 0.1.8.
0.1.11: the replay carries only the key in use; a null sibling key made a verbatim pass-back fail (0.1.9-0.1.10).
"""
from __future__ import annotations

import pytest
from test_surface import MOMENT, envelope, invoke, public_server  # noqa: F401  (fixture)

from horosa_skill.errors import ToolValidationError

from horosa_public.surface import public_input_schema, render_public_result, resolve_place, validate_public_payload, validate_public_shape

RECORD = "tr1-" + "a5" * 1344
LINES = [{"value": v, "change": c} for v, c in ((0, False), (1, True), (1, False), (0, False), (1, False), (0, True))]


def _cast_envelope(cast: dict) -> dict:
    env = envelope()
    env["data"]["cast"] = cast
    return env


def test_seed_takes_a_full_true_random_record_and_nothing_else_grows():
    assert len(RECORD) == 2692
    assert public_input_schema("tarot")["properties"]["seed"]["maxLength"] == 4096
    def accept(payload: dict) -> dict:   # the server's order: raw shape, place policy, then the full check
        return validate_public_payload("tarot", payload, injected=resolve_place("tarot", validate_public_shape("tarot", payload)).injected)

    assert accept({**MOMENT, "seed": RECORD})["seed"] == RECORD
    with pytest.raises(ToolValidationError):
        accept({**MOMENT, "seed": "x" * 4097})
    with pytest.raises(ToolValidationError):   # other text fields keep the 2048 cap
        accept({**MOMENT, "question": "x" * 2049})


def test_tarot_result_carries_the_replay_and_passing_it_back_reaches_the_engine(public_server):
    server, service, _ = public_server
    service.result = _cast_envelope({"method": "random", "random": True, "source": "system", "replay": {"seed": RECORD}})
    first = invoke(server, "tarot", {**MOMENT, "defaults_accepted": True})
    assert not first.is_error and "seed" not in service.calls[-1][1]
    cast = first.structured_content["cast"]
    assert cast["method"] == "random" and cast["random"] is True and cast["replay"]["seed"] == RECORD
    # 0.1.11: exactly as received; the old test dropped null keys first and hid that the live replay was rejected.
    assert cast["replay"] == {"seed": RECORD}
    again = invoke(server, "tarot", {**MOMENT, **cast["replay"], "defaults_accepted": True})
    assert not again.is_error and service.calls[-1][1]["seed"] == RECORD


def test_sixyao_result_carries_the_lines_and_passing_them_back_reaches_the_engine(public_server):
    server, service, _ = public_server
    service.result = _cast_envelope({"method": "yarrow", "random": True, "source": "system", "replay": {"lines": LINES}})
    first = invoke(server, "sixyao", {**MOMENT, "defaults_accepted": True})
    assert not first.is_error and "lines" not in service.calls[-1][1] and "castMethod" not in service.calls[-1][1]
    cast = first.structured_content["cast"]
    assert cast["method"] == "yarrow" and cast["random"] is True and cast["replay"]["lines"] == LINES
    assert cast["replay"] == {"lines": LINES}
    again = invoke(server, "sixyao", {**MOMENT, **cast["replay"], "defaults_accepted": True})
    assert not again.is_error and service.calls[-1][1]["lines"] == LINES


def test_sixyao_cast_method_is_a_closed_choice(public_server):
    server, service, _ = public_server
    for method in ("yarrow", "coins", "time"):
        assert not invoke(server, "sixyao", {**MOMENT, "castMethod": method, "defaults_accepted": True}).is_error
        assert service.calls[-1][1]["castMethod"] == method
    assert invoke(server, "sixyao", {**MOMENT, "castMethod": "dice", "defaults_accepted": True}).is_error


def test_replay_keys_that_are_not_public_inputs_are_not_forwarded():
    # Jingjue-style replay ({"options": {"seed": ...}}) is not a public input of any tool: no cast is exposed.
    nested = render_public_result("tarot", _cast_envelope({"method": "random", "random": True, "replay": {"options": {"seed": RECORD}}}))
    assert nested.cast is None
    # A tool without a seed input never exposes one, even if the engine returned it.
    chart = render_public_result("chart", _cast_envelope({"method": "random", "random": True, "replay": {"seed": RECORD}}))
    assert chart.cast is None
    # Deterministic results without a cast stay exactly as before.
    assert render_public_result("tarot", envelope()).cast is None
