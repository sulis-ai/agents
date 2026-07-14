"""Unit tests for the pure diagram-authoring composers (no MCP, no I/O).

Cover both compose paths `_diagram_authoring` exposes:
  - `compose_statemachine` — deterministic id, `initial_state ∈ states` gate,
    `states` / `transitions` / `terminal_states` / `state` structural gates;
  - `compose_derivedartifact` + `encode_derived_from` — the JSON-ENCODED
    `derived_from` array (schema L29/L68), injected `valid_from`, required
    fields, and enum gates.

These are the code-level gates enforced BEFORE the MCP ever sees an entity, so
a malformed shape fails loud in-process rather than as a runtime rejection.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent  # plugins/sulis/scripts
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _diagram_authoring import (  # noqa: E402
    compose_derivedartifact,
    compose_statemachine,
    encode_derived_from,
)


# ─── StateMachine ────────────────────────────────────────────────────────────


def _sm_kwargs(**over):
    base = dict(
        name="order-lifecycle",
        for_entity_type="order",
        for_domain="dna:tenant:0123456789ABCDEFGHJKMNPQRS",
        states=["draft", "placed", "shipped", "cancelled"],
        initial_state="draft",
        transitions=[
            "draft -> placed via place",
            "placed -> shipped via ship",
            "placed -> cancelled via cancel [within 24h]",
        ],
        terminal_states=["shipped", "cancelled"],
        state="active",
        seed="order-lifecycle",
    )
    base.update(over)
    return base


def test_statemachine_id_is_deterministic_and_well_formed():
    sm1 = compose_statemachine(**_sm_kwargs())
    sm2 = compose_statemachine(**_sm_kwargs())
    assert sm1["id"] == sm2["id"]
    assert sm1["id"].startswith("dna:statemachine:")
    ulid = sm1["id"].split(":")[-1]
    assert len(ulid) == 26
    assert all(c in "0123456789ABCDEFGHJKMNPQRSTVWXYZ" for c in ulid)


def test_statemachine_seed_changes_id():
    a = compose_statemachine(**_sm_kwargs(seed="one"))
    b = compose_statemachine(**_sm_kwargs(seed="two"))
    assert a["id"] != b["id"]


def test_statemachine_carries_required_fields_and_optionals():
    sm = compose_statemachine(**_sm_kwargs())
    for key in (
        "id", "name", "for_entity_type", "for_domain", "states",
        "initial_state", "transitions", "state", "sys_status",
    ):
        assert key in sm, key
    assert sm["sys_status"] == "active"
    assert sm["for_entity_type"] == "order"
    assert sm["for_domain"].startswith("dna:tenant:")
    assert sm["terminal_states"] == ["shipped", "cancelled"]


def test_statemachine_terminal_states_omitted_when_absent():
    sm = compose_statemachine(**_sm_kwargs(terminal_states=None))
    assert "terminal_states" not in sm


def test_statemachine_rejects_initial_state_not_in_states():
    with pytest.raises(ValueError, match="initial_state"):
        compose_statemachine(**_sm_kwargs(initial_state="nope"))


def test_statemachine_rejects_fewer_than_two_states():
    with pytest.raises(ValueError, match="at least 2"):
        compose_statemachine(**_sm_kwargs(states=["only"], initial_state="only"))


def test_statemachine_rejects_empty_transitions():
    with pytest.raises(ValueError, match="transitions"):
        compose_statemachine(**_sm_kwargs(transitions=[]))


def test_statemachine_rejects_stray_terminal_state():
    with pytest.raises(ValueError, match="terminal_states"):
        compose_statemachine(**_sm_kwargs(terminal_states=["ghost"]))


def test_statemachine_rejects_bad_state_enum():
    with pytest.raises(ValueError, match="state"):
        compose_statemachine(**_sm_kwargs(state="live"))


# ─── DerivedArtifact ─────────────────────────────────────────────────────────


def _da_kwargs(**over):
    base = dict(
        name="state-diagrams.md for order-lifecycle",
        target_path=".specifications/order/diagrams/state-diagrams.md",
        tenant="dna:tenant:0123456789ABCDEFGHJKMNPQRS",
        derived_from=["dna:statemachine:0123456789ABCDEFGHJKMNPQRS"],
        valid_from="2026-07-14T00:00:00+00:00",
        seed="order-state-diagram",
    )
    base.update(over)
    return base


def test_encode_derived_from_wraps_each_ref_as_entity():
    encoded = encode_derived_from(
        ["dna:statemachine:0123456789ABCDEFGHJKMNPQRS",
         "dna:requirement:0123456789ABCDEFGHJKMNPQRS"]
    )
    parsed = json.loads(encoded)
    assert parsed == [
        {"kind": "entity", "ref": "dna:statemachine:0123456789ABCDEFGHJKMNPQRS"},
        {"kind": "entity", "ref": "dna:requirement:0123456789ABCDEFGHJKMNPQRS"},
    ]


def test_encode_derived_from_requires_at_least_one_ref():
    with pytest.raises(ValueError, match="at least one"):
        encode_derived_from([])


def test_derivedartifact_derived_from_is_json_encoded_array_string():
    da = compose_derivedartifact(**_da_kwargs())
    assert isinstance(da["derived_from"], str)  # a STRING, not a native array
    parsed = json.loads(da["derived_from"])
    assert parsed == [
        {"kind": "entity", "ref": "dna:statemachine:0123456789ABCDEFGHJKMNPQRS"}
    ]


def test_derivedartifact_carries_required_fields():
    da = compose_derivedartifact(**_da_kwargs())
    for key in (
        "id", "name", "belongs_to_tenant", "type", "target_path",
        "derived_from", "state", "valid_from", "sys_status",
    ):
        assert key in da, key
    assert da["id"].startswith("dna:derivedartifact:")
    assert da["belongs_to_tenant"].startswith("dna:tenant:")
    assert da["type"] == "diagram"
    assert da["content_type"] == "mermaid"
    assert da["state"] == "active"
    assert da["sys_status"] == "active"


def test_derivedartifact_valid_from_is_injected_not_clocked():
    da = compose_derivedartifact(**_da_kwargs(valid_from="1999-12-31T23:59:59+00:00"))
    assert da["valid_from"] == "1999-12-31T23:59:59+00:00"


def test_derivedartifact_id_is_deterministic():
    a = compose_derivedartifact(**_da_kwargs())
    b = compose_derivedartifact(**_da_kwargs())
    assert a["id"] == b["id"]


def test_derivedartifact_content_type_omitted_when_none():
    da = compose_derivedartifact(**_da_kwargs(content_type=None))
    assert "content_type" not in da


def test_derivedartifact_synthesis_workflow_ref_included_when_given():
    ref = "dna:workflow:0123456789ABCDEFGHJKMNPQRS"
    da = compose_derivedartifact(**_da_kwargs(synthesis_workflow_ref=ref))
    assert da["synthesis_workflow_ref"] == ref


def test_derivedartifact_rejects_empty_derived_from():
    with pytest.raises(ValueError, match="at least one"):
        compose_derivedartifact(**_da_kwargs(derived_from=[]))


def test_derivedartifact_rejects_bad_type_enum():
    with pytest.raises(ValueError, match="type"):
        compose_derivedartifact(**_da_kwargs(type="picture"))


def test_derivedartifact_rejects_bad_state_enum():
    with pytest.raises(ValueError, match="state"):
        compose_derivedartifact(**_da_kwargs(state="live"))


def test_derivedartifact_rejects_missing_valid_from():
    with pytest.raises(ValueError, match="valid_from"):
        compose_derivedartifact(**_da_kwargs(valid_from=""))
