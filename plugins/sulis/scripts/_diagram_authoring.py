"""Pure compose helpers for the diagram-authoring CLIs.

Two entity shapes are composed here, both persisted through the brain-runtime
MCP by their sibling CLIs (`sulis-author-statemachine`, `sulis-emit-derivedartifact`):

  - `compose_statemachine` — a foundation StateMachine: the allowed states +
    transitions for one (user-domain) entity type, scoped to a Tenant via
    `for_domain`. The renderer reads its `transitions` shorthand
    (`from -> to via step [guard]`) to draw a Mermaid state diagram.
  - `compose_derivedartifact` — a foundation DerivedArtifact: the catalogue
    entry for a rendered, never-hand-authored file (e.g. the state-diagram
    markdown the renderer just wrote). `derived_from` is a JSON-ENCODED array
    of content-addressed source references (schema L29 / L68).

Both are PURE (no I/O, no clock): ids are deterministic from a caller-supplied
seed, and `valid_from` is injected by the caller — so the whole compose can be
planned and unit-tested before the MCP session opens. This mirrors the
`_scenario_authoring` / `_requirement_emission` composers the two authoring CLIs
already lean on; the persistence seam is the runtime's, never re-implemented here.
"""

from __future__ import annotations

import hashlib
import json
from typing import Final

# Crockford base32 — the ULID alphabet (no I/L/O/U); same convention as
# `_scenario_authoring._ulid` and `_requirement_emission._deterministic_ulid_from`.
_CROCKFORD: Final[str] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid(seed: str) -> str:
    """Stable 26-char Crockford-base32 ULID derived from `seed`.

    Same seed ⇒ same id ⇒ re-authoring overwrites in place rather than
    duplicating. 17 bytes of the sha256 digest give 136 bits; masked to the
    130 bits a 26-char ULID encodes.
    """
    n = int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:17], "big") & (
        (1 << 130) - 1
    )
    out: list[str] = []
    for _ in range(26):
        out.append(_CROCKFORD[n & 0x1F])
        n >>= 5
    return "".join(reversed(out))


# ─── StateMachine ───────────────────────────────────────────────────────────

# The schema's `state` lifecycle enum (draft|active|deprecated) — the
# authoring-time default is `active`.
_STATEMACHINE_STATES: Final[frozenset[str]] = frozenset({"draft", "active", "deprecated"})


def compose_statemachine(
    *,
    name: str,
    for_entity_type: str,
    for_domain: str,
    states: list[str],
    initial_state: str,
    transitions: list[str],
    seed: str,
    terminal_states: list[str] | None = None,
    state: str = "active",
) -> dict:
    """Compose one StateMachine entity dict. Pure — no I/O.

    Structural gates enforced here (before the MCP ever sees the entity):
      - `states` is a list of ≥2 strings (the schema's `minItems: 2`);
      - `initial_state` ∈ `states`;
      - `transitions` is a non-empty list (`minItems: 1`);
      - any `terminal_states` are a subset of `states`;
      - `state` ∈ {draft, active, deprecated}.

    Args:
        for_entity_type: the slug of the governed entity type — e.g. "order".
            A user-domain entity name is fine; it need not exist in the brain.
        for_domain: a `dna:tenant:<ULID>` reference (the schema names the field
            `for_domain` but its pattern is the TENANT ref — the state machine
            is scoped to one business, not a domain slug).
        transitions: each entry the renderer's shorthand
            `"from_state -> to_state via step_slug [guard]"`.
        seed: stable seed → deterministic id (`dna:statemachine:<ulid>`).

    Raises:
        ValueError: on any structural violation above. Fail loud before persist.
    """
    if not name:
        raise ValueError("compose_statemachine: `name` is required")
    if not for_entity_type:
        raise ValueError("compose_statemachine: `for_entity_type` is required")
    if not for_domain:
        raise ValueError(
            "compose_statemachine: `for_domain` (a dna:tenant:<ULID> ref) is required"
        )
    if not isinstance(states, list) or len(states) < 2:
        raise ValueError(
            "compose_statemachine: `states` must be a list of at least 2 states"
        )
    if not all(isinstance(s, str) and s for s in states):
        raise ValueError("compose_statemachine: every state must be a non-empty string")
    if initial_state not in states:
        raise ValueError(
            f"compose_statemachine: initial_state {initial_state!r} is not one of "
            f"states {states!r}"
        )
    if not isinstance(transitions, list) or not transitions:
        raise ValueError(
            "compose_statemachine: `transitions` must be a non-empty list"
        )
    if terminal_states:
        stray = [t for t in terminal_states if t not in states]
        if stray:
            raise ValueError(
                f"compose_statemachine: terminal_states {stray!r} are not in "
                f"states {states!r}"
            )
    if state not in _STATEMACHINE_STATES:
        raise ValueError(
            f"compose_statemachine: state {state!r} must be one of "
            f"{sorted(_STATEMACHINE_STATES)}"
        )

    statemachine: dict = {
        "id": f"dna:statemachine:{_ulid(f'statemachine:{seed}')}",
        "name": name,
        "for_entity_type": for_entity_type,
        "for_domain": for_domain,
        "states": states,
        "initial_state": initial_state,
        "transitions": transitions,
        "state": state,
        "sys_status": "active",
    }
    if terminal_states:
        statemachine["terminal_states"] = terminal_states
    return statemachine


# ─── DerivedArtifact ────────────────────────────────────────────────────────

# The schema's `type` and `state` enums.
_DERIVEDARTIFACT_TYPES: Final[frozenset[str]] = frozenset(
    {"documentation", "diagram", "manifest", "schema", "render", "other"}
)
_DERIVEDARTIFACT_STATES: Final[frozenset[str]] = frozenset(
    {"provisional", "active", "archived", "superseded", "deprecated"}
)


def encode_derived_from(refs: list[str]) -> str:
    """Encode source entity refs as the schema's JSON-encoded `derived_from` array.

    Each ref becomes a content-addressed `{"kind": "entity", "ref": "<ref>"}`
    entry (schema L68). The whole array is JSON-encoded to a STRING because the
    schema types `derived_from` as `string` ("JSON-encoded array per L29"),
    not a native array. Returns e.g. ``'[{"kind": "entity", "ref": "dna:..."}]'``.
    """
    if not refs:
        raise ValueError(
            "encode_derived_from: at least one source ref is required — a "
            "DerivedArtifact must derive from something"
        )
    return json.dumps([{"kind": "entity", "ref": ref} for ref in refs])


def compose_derivedartifact(
    *,
    name: str,
    target_path: str,
    tenant: str,
    derived_from: list[str],
    valid_from: str,
    seed: str,
    type: str = "diagram",
    content_type: str | None = "mermaid",
    state: str = "active",
    synthesis_workflow_ref: str | None = None,
) -> dict:
    """Compose one DerivedArtifact entity dict. Pure — no I/O, no clock.

    Args:
        target_path: where the rendered file lands (relative to the Project
            source), e.g. ".specifications/x/diagrams/state-diagrams.md".
        tenant: `dna:tenant:<ULID>` → `belongs_to_tenant`.
        derived_from: source entity refs (each `dna:<type>:<ulid>`); encoded via
            `encode_derived_from` into the schema's JSON-encoded array string.
        valid_from: an ISO-8601 date-time string — INJECTED by the caller (the
            CLI stamps `datetime.now(timezone.utc)`), never read from the clock
            here, so this stays pure and unit-testable.
        seed: stable seed → deterministic id (`dna:derivedartifact:<ulid>`).
        type: one of {documentation, diagram, manifest, schema, render, other}.
        content_type: wire format (markdown|yaml|json|jsonld|mermaid|…) or None.
        synthesis_workflow_ref: optional `dna:workflow:<ulid>` — the Workflow
            that produces this artifact.

    Raises:
        ValueError: on a missing required field or an out-of-enum type/state.
    """
    if not name:
        raise ValueError("compose_derivedartifact: `name` is required")
    if not target_path:
        raise ValueError("compose_derivedartifact: `target_path` is required")
    if not tenant:
        raise ValueError(
            "compose_derivedartifact: `tenant` (a dna:tenant:<ULID> ref) is required"
        )
    if not valid_from:
        raise ValueError(
            "compose_derivedartifact: `valid_from` (an ISO-8601 date-time) is required"
        )
    if type not in _DERIVEDARTIFACT_TYPES:
        raise ValueError(
            f"compose_derivedartifact: type {type!r} must be one of "
            f"{sorted(_DERIVEDARTIFACT_TYPES)}"
        )
    if state not in _DERIVEDARTIFACT_STATES:
        raise ValueError(
            f"compose_derivedartifact: state {state!r} must be one of "
            f"{sorted(_DERIVEDARTIFACT_STATES)}"
        )

    artifact: dict = {
        "id": f"dna:derivedartifact:{_ulid(f'derivedartifact:{seed}')}",
        "name": name,
        "belongs_to_tenant": tenant,
        "type": type,
        "target_path": target_path,
        "derived_from": encode_derived_from(derived_from),
        "state": state,
        "valid_from": valid_from,
        "sys_status": "active",
    }
    if content_type:
        artifact["content_type"] = content_type
    if synthesis_workflow_ref:
        artifact["synthesis_workflow_ref"] = synthesis_workflow_ref
    return artifact
