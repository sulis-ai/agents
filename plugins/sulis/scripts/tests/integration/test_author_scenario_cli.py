"""Integration tests for ``sulis-author-scenario`` — the MCP-native Scenario
authoring CLI (the /sulis:specify intake).

These drive the REAL ``brain-runtime-mcp`` stdio server against a per-test temp
brain root (schema + c4b-lineage validation is the runtime's own, no mocks), and
assert the persisted Scenario reads back with its executable acceptance oracle
intact and validating against the CANONICAL schema — i.e. the MCP ``entities_save``
ACCEPTS the shape the change engine reads, proving GAP 6 is closed without the
hand-built ``entities_save`` bypass the dogfood run needed.

Gated: skipped when ``brain-runtime-mcp`` is not on PATH or the canonical
vendored schemas dir is absent — the same availability contract the CLI needs at
runtime.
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
_CLI = _SCRIPTS_DIR / "sulis-author-scenario"
_SCHEMAS_DIR = Path("/Users/iain/dev/repos/plugins/plugins/sulis-brain/schemas")

if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

_MISSING_MCP = shutil.which("brain-runtime-mcp") is None
_MISSING_SCHEMAS = not _SCHEMAS_DIR.is_dir()
pytestmark = pytest.mark.skipif(
    _MISSING_MCP or _MISSING_SCHEMAS,
    reason="requires brain-runtime-mcp on PATH and the canonical schemas dir",
)

from _mcp_client import BrainRuntimeMCP  # noqa: E402
from _scenario_authoring import _ulid  # noqa: E402


# ─── fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def brain_root(tmp_path: Path) -> Path:
    """A temp brain root: brain.json pointing at the canonical schemas + an
    empty instances/ dir."""
    root = tmp_path / ".brain"
    (root / "instances").mkdir(parents=True)
    (root / "brain.json").write_text(
        json.dumps(
            {
                "instances": "instances",
                "schemas": str(_SCHEMAS_DIR),
                "default_domain": "product-development",
            }
        ),
        encoding="utf-8",
    )
    return root


@pytest.fixture
def seeded_refs(brain_root: Path) -> dict:
    """Seed the backing chain a Scenario's refs need so c4b resolves at save:
    Tenant (Step/Workflow for_domain) + Product -> Opportunity -> Requirement
    (scenario.verifies). Returns the refs the journey spec points at.

    Saved in dependency order through the SAME MCP seam the CLI uses.
    """
    tenant_id = "dna:tenant:" + _ulid("scn:tenant")
    product_id = "dna:product:" + _ulid("scn:product")
    opp_id = "dna:opportunity:" + _ulid("scn:opportunity")
    req_id = "dna:requirement:" + _ulid("scn:requirement")
    with BrainRuntimeMCP(brain_root) as mcp:
        mcp.save("tenant", {
            "id": tenant_id, "name": "Scn Co", "kind": "company",
            "state": "active", "sys_status": "active",
        })
        mcp.save("product", {
            "id": product_id, "name": "Scn Product",
            "belongs_to_tenant": tenant_id, "state": "active",
            "sys_status": "active",
        })
        mcp.save("opportunity", {
            "id": opp_id, "for_product": product_id,
            "job_statement": "When I author a scenario, I want a runnable "
                             "oracle, so the change engine can execute it.",
            "state": "validated", "sys_status": "active",
        })
        mcp.save("requirement", {
            "id": req_id, "statement": "The system shall add two numbers.",
            "priority": "must", "source": opp_id, "verification_method": "test",
            "state": "draft", "sys_status": "active",
        })
    return {"tenant": tenant_id, "requirement": req_id}


def _run_cli(spec: dict, brain_root: Path, tmp_path: Path) -> tuple[dict, int]:
    spec_path = tmp_path / "journey.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out_path = tmp_path / "scenarios.jsonld"
    proc = subprocess.run(
        [sys.executable, str(_CLI), "--journey", str(spec_path),
         "--out", str(out_path), "--emit", "--brain-root", str(brain_root)],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.stdout.strip(), f"no stdout; stderr={proc.stderr!r}"
    return json.loads(proc.stdout), proc.returncode


def _spec(refs: dict, acceptance: list[dict]) -> dict:
    return {
        "name": "add(a, b) returns the sum",
        "verifies": [refs["requirement"]],
        "tenant": refs["tenant"],
        "seed": "add-scenario-oracle",
        "data_shape": "pure-compute",
        "acceptance": acceptance,
        "steps": [
            {"instruction": "Call add with two numbers",
             "asserts": ["it returns their sum"]},
        ],
    }


# ─── Test 1: author a scenario WITH a multi-oracle acceptance ────────────────


def test_author_scenario_with_acceptance_persists_and_validates(
    brain_root, seeded_refs, tmp_path
):
    acceptance = [
        {"args": [2, 3], "expect": 5, "coverage_class": "happy"},
        {"given": "x", "expect_raises": "TypeError", "coverage_class": "error"},
        {"given": 5, "property": "deterministic", "coverage_class": "happy"},
    ]
    env, rc = _run_cli(_spec(seeded_refs, acceptance), brain_root, tmp_path)
    assert rc == 0, env
    assert env["ok"] is True, env
    assert env["data"]["emitted"] == {"step": 1, "workflow": 1, "scenario": 1}

    scenario_id = env["data"]["scenario_id"]
    with BrainRuntimeMCP(brain_root) as mcp:
        sc = mcp.get("scenario", scenario_id)
    assert sc is not None, "scenario did not persist"
    # The MCP ACCEPTED the acceptance shape (schema-valid) and it round-trips
    # VERBATIM — the value, exception, and property oracles all survive.
    assert sc["acceptance"] == acceptance
    assert sc["data_shape"] == "pure-compute"
    assert sc["verifies"] == [seeded_refs["requirement"]]
    # GAP 7: no surface field on the persisted entity.
    assert "surface" not in sc
    # GAP 8: exercises omitted -> not stamped.
    assert "exercises" not in sc


# ─── Test 2: a schema-malformed acceptance item is rejected by the MCP ───────


def test_scenario_with_schema_invalid_acceptance_is_rejected(
    brain_root, seeded_refs, tmp_path
):
    # `expect_raises` must be a STRING (exception type name). A non-string passes
    # the tool's local anyOf floor (the key is present) but the canonical schema
    # rejects it — proving the runtime, not just the tool, guards well-formedness.
    acceptance = [{"given": 1, "expect_raises": 123}]
    env, rc = _run_cli(_spec(seeded_refs, acceptance), brain_root, tmp_path)
    assert rc == 1, env
    assert env["ok"] is False, env
    assert "brain-runtime" in env["error"].lower() or "reject" in env["error"].lower(), env
