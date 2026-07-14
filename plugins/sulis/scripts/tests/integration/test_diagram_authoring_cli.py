"""Integration tests for the diagram-authoring CLIs — `sulis-author-statemachine`
and `sulis-emit-derivedartifact`.

These drive the REAL `brain-runtime-mcp` stdio server against a per-test temp
brain root (so schema + c4b-lineage validation is the runtime's own, no mocks),
and assert the persisted instances read back intact: a StateMachine's
states/transitions survive, and a DerivedArtifact's `derived_from` round-trips as
the JSON-encoded array the schema types it as — parsing back to the entity ref.

Gated: skipped when `brain-runtime-mcp` is not on PATH or the canonical vendored
schemas dir is absent — the same availability contract the CLIs need at runtime.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_SCRIPTS_DIR = _HERE.parent.parent  # plugins/sulis/scripts
_SM_CLI = _SCRIPTS_DIR / "sulis-author-statemachine"
_DA_CLI = _SCRIPTS_DIR / "sulis-emit-derivedartifact"
_SCHEMAS_DIR = Path("/Users/iain/dev/repos/plugins/plugins/sulis-brain/schemas")

if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

_MISSING_MCP = shutil.which("brain-runtime-mcp") is None
_MISSING_SCHEMAS = not _SCHEMAS_DIR.is_dir()
pytestmark = pytest.mark.skipif(
    _MISSING_MCP or _MISSING_SCHEMAS,
    reason="requires brain-runtime-mcp on PATH and the canonical schemas dir",
)

from _diagram_authoring import _ulid  # noqa: E402
from _mcp_client import BrainRuntimeMCP  # noqa: E402


# ─── fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def brain_root(tmp_path: Path) -> Path:
    """A temp brain root: brain.json pointing at the canonical schemas + an
    empty instances/ dir.

    `default_domain` is `foundation` because both entity types under test —
    StateMachine and DerivedArtifact — are foundation entities, and the runtime
    writes every entity to the single configured domain (validating against
    `{schemas}/{domain}/{type}.schema.json`). `derivedartifact.schema.json` is
    vendored ONLY under `foundation`, so a product-development brain cannot
    persist one; `tenant` + `statemachine` schemas both also exist under
    `foundation`, so the whole chain resolves here.
    """
    root = tmp_path / ".brain"
    (root / "instances").mkdir(parents=True)
    (root / "brain.json").write_text(
        json.dumps(
            {
                "instances": "instances",
                "schemas": str(_SCHEMAS_DIR),
                "default_domain": "foundation",
            }
        ),
        encoding="utf-8",
    )
    return root


@pytest.fixture
def seeded_tenant(brain_root: Path) -> str:
    """Seed a Tenant so a StateMachine's `for_domain` and a DerivedArtifact's
    `belongs_to_tenant` resolve. Returns the tenant ref."""
    tenant_id = "dna:tenant:" + _ulid("diagram:tenant")
    with BrainRuntimeMCP(brain_root) as mcp:
        mcp.save("tenant", {
            "id": tenant_id, "name": "Diagram Co", "kind": "company",
            "state": "active", "sys_status": "active",
        })
    return tenant_id


def _run(cli: Path, argv: list[str]) -> tuple[dict, int]:
    proc = subprocess.run(
        [sys.executable, str(cli), *argv],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.stdout.strip(), f"no stdout; stderr={proc.stderr!r}"
    return json.loads(proc.stdout), proc.returncode


# ─── Test 1: author a StateMachine, read it back ─────────────────────────────


def test_author_statemachine_persists_and_reads_back(
    brain_root, seeded_tenant, tmp_path
):
    states = ["draft", "placed", "shipped", "cancelled"]
    transitions = [
        "draft -> placed via place",
        "placed -> shipped via ship",
        "placed -> cancelled via cancel [within 24h]",
    ]
    spec = {
        "name": "order-lifecycle",
        "for_entity_type": "order",
        "for_domain": seeded_tenant,
        "states": states,
        "initial_state": "draft",
        "terminal_states": ["shipped", "cancelled"],
        "transitions": transitions,
        "state": "active",
        "seed": "order-lifecycle",
    }
    spec_path = tmp_path / "sm.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    env, rc = _run(_SM_CLI, ["--spec", str(spec_path),
                             "--brain-root", str(brain_root)])
    assert rc == 0, env
    assert env["ok"] is True, env
    sm_id = env["data"]["statemachine_id"]
    assert sm_id.startswith("dna:statemachine:")

    with BrainRuntimeMCP(brain_root) as mcp:
        sm = mcp.get("statemachine", sm_id)
    assert sm is not None, "statemachine did not persist"
    assert sm["states"] == states
    assert sm["transitions"] == transitions
    assert sm["initial_state"] == "draft"
    assert sm["for_entity_type"] == "order"
    assert sm["for_domain"] == seeded_tenant


# ─── Test 2: emit a DerivedArtifact referencing the StateMachine ─────────────


def test_emit_derivedartifact_derived_from_round_trips(
    brain_root, seeded_tenant, tmp_path
):
    # First author a statemachine to reference as the derivation source.
    spec = {
        "name": "order-lifecycle",
        "for_entity_type": "order",
        "for_domain": seeded_tenant,
        "states": ["draft", "placed"],
        "initial_state": "draft",
        "transitions": ["draft -> placed via place"],
        "seed": "order-lifecycle-da",
    }
    spec_path = tmp_path / "sm.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    sm_env, sm_rc = _run(_SM_CLI, ["--spec", str(spec_path),
                                   "--brain-root", str(brain_root)])
    assert sm_rc == 0, sm_env
    sm_id = sm_env["data"]["statemachine_id"]

    env, rc = _run(_DA_CLI, [
        "--target-path", ".specifications/order/diagrams/state-diagrams.md",
        "--name", "state-diagrams.md for order-lifecycle",
        "--type", "diagram",
        "--content-type", "mermaid",
        "--tenant", seeded_tenant,
        "--derived-from", sm_id,
        "--valid-from", "2026-07-14T00:00:00+00:00",
        "--seed", "order-state-diagram",
        "--brain-root", str(brain_root),
    ])
    assert rc == 0, env
    assert env["ok"] is True, env
    da_id = env["data"]["derivedartifact_id"]
    assert da_id.startswith("dna:derivedartifact:")

    with BrainRuntimeMCP(brain_root) as mcp:
        da = mcp.get("derivedartifact", da_id)
    assert da is not None, "derivedartifact did not persist"
    assert da["belongs_to_tenant"] == seeded_tenant
    assert da["type"] == "diagram"
    assert da["content_type"] == "mermaid"
    assert da["target_path"] == ".specifications/order/diagrams/state-diagrams.md"
    # The load-bearing assertion: derived_from persisted as the JSON-encoded
    # array string, and parses back to the source statemachine ref.
    assert isinstance(da["derived_from"], str)
    parsed = json.loads(da["derived_from"])
    assert parsed == [{"kind": "entity", "ref": sm_id}]


# ─── Test 3: a structurally-bad statemachine fails before persist ────────────


def test_author_statemachine_rejects_initial_state_not_in_states(
    brain_root, seeded_tenant, tmp_path
):
    spec = {
        "name": "bad-lifecycle",
        "for_entity_type": "order",
        "for_domain": seeded_tenant,
        "states": ["draft", "placed"],
        "initial_state": "ghost",
        "transitions": ["draft -> placed via place"],
        "seed": "bad-lifecycle",
    }
    spec_path = tmp_path / "bad.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    env, rc = _run(_SM_CLI, ["--spec", str(spec_path),
                             "--brain-root", str(brain_root)])
    assert rc == 1, env
    assert env["ok"] is False, env
    assert "initial_state" in env["error"], env
