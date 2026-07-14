"""Integration tests for ``sulis-render-usecase`` — the mermaid use-case VIEW of
the actor + scenario + requirement graph.

These drive the REAL ``brain-runtime-mcp`` stdio server against a per-test temp
brain root (schema + c4b-lineage validation is the runtime's own, no mocks). The
backing graph is seeded through the SAME MCP path the CLI reads back — tenant →
product → opportunity → actor → requirements → scenario — then the CLI renders
the diagram and the resulting mermaid is asserted.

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
_CLI = _SCRIPTS_DIR / "sulis-render-usecase"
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
from _scenario_authoring import _ulid, assemble_scenario_graph  # noqa: E402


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


def _slug(entity_ref: str) -> str:
    return entity_ref.rsplit(":", 1)[-1]


@pytest.fixture
def seeded_graph(brain_root: Path) -> dict:
    """Seed the whole chain the use-case view reads:

    tenant → product → opportunity → actor
      → req_opp   (opportunity-sourced) verified by a Scenario
      → req_actor (actor-sourced,  no scenario → itself a use-case)

    Returns the refs the CLI selects on.
    """
    tenant_id = "dna:tenant:" + _ulid("uc:tenant")
    product_id = "dna:product:" + _ulid("uc:product")
    opp_id = "dna:opportunity:" + _ulid("uc:opp")
    actor_id = "dna:actor:" + _ulid("uc:actor")
    req_opp_id = "dna:requirement:" + _ulid("uc:req-opp")
    req_actor_id = "dna:requirement:" + _ulid("uc:req-actor")

    with BrainRuntimeMCP(brain_root) as mcp:
        mcp.save("tenant", {
            "id": tenant_id, "name": "UC Co", "kind": "company",
            "state": "active", "sys_status": "active",
        })
        mcp.save("product", {
            "id": product_id, "name": "UC Product",
            "belongs_to_tenant": tenant_id, "state": "active",
            "sys_status": "active",
        })
        mcp.save("opportunity", {
            "id": opp_id, "for_product": product_id,
            "job_statement": "When a need is raised I want it captured.",
            "state": "validated", "sys_status": "active",
        })
        mcp.save("actor", {
            "id": actor_id, "name": "Alice Broker", "kind": "person",
            "belongs_to_tenant": tenant_id, "sys_status": "active",
        })
        mcp.save("requirement", {
            "id": req_opp_id, "statement": "The system shall capture a need.",
            "priority": "must", "source": opp_id, "verification_method": "test",
            "state": "draft", "sys_status": "active",
        })
        mcp.save("requirement", {
            "id": req_actor_id,
            "statement": "The broker shall review a submitted claim.",
            "priority": "must", "source": actor_id, "verification_method": "test",
            "state": "draft", "sys_status": "active",
        })
        # One Scenario verifying the opportunity-sourced requirement.
        bundle = assemble_scenario_graph(
            name="Capture a raised need",
            verifies=[req_opp_id], tenant=tenant_id, seed="uc-capture-journey",
            steps=[{"instruction": "Raise a need",
                    "asserts": ["the need is captured"]}],
        )
        for step in bundle["steps"]:
            mcp.save("step", step)
        mcp.save("workflow", bundle["workflows"][0])
        mcp.save("scenario", bundle["scenarios"][0])

    return {
        "opp": opp_id, "actor": actor_id,
        "req_opp": req_opp_id, "req_actor": req_actor_id,
        "scenario": bundle["scenarios"][0]["id"],
        "actor_name": "Alice Broker",
        "scenario_name": "Capture a raised need",
    }


def _run_cli(brain_root: Path, *cli_args: str) -> tuple[str, str, int]:
    proc = subprocess.run(
        [sys.executable, str(_CLI), "--brain-root", str(brain_root), *cli_args],
        capture_output=True, text=True, timeout=120,
    )
    return proc.stdout, proc.stderr, proc.returncode


# ─── Test A: --source <opportunity> renders actor + use-case + edge ──────────


def test_source_opportunity_renders_actor_usecase_and_edge(brain_root, seeded_graph):
    stdout, stderr, rc = _run_cli(brain_root, "--source", seeded_graph["opp"])
    assert rc == 0, stderr
    md = stdout

    assert "### Use Cases" in md
    assert "flowchart LR" in md

    # The opportunity-sourced requirement has no stakeholder actor → the generic
    # "User" actor node, rendered as a stadium node.
    assert 'actor_user(["User"])' in md

    # Its verifying Scenario is the use-case node (subroutine shape), labelled by
    # the scenario name.
    uc_id = f"uc_{_slug(seeded_graph['scenario'])}"
    assert f'{uc_id}[["{seeded_graph["scenario_name"]}"]]' in md

    # The edge runs actor → use-case.
    assert f"actor_user --> {uc_id}" in md


# ─── Test B: --ids on the actor-sourced requirement resolves the real actor ──


def test_ids_actor_sourced_resolves_real_actor(brain_root, seeded_graph):
    stdout, stderr, rc = _run_cli(brain_root, "--ids", seeded_graph["req_actor"])
    assert rc == 0, stderr
    md = stdout

    # The actor-sourced requirement resolves to the REAL actor node, labelled by
    # the actor's name.
    actor_node = f"actor_{_slug(seeded_graph['actor'])}"
    assert f'{actor_node}(["{seeded_graph["actor_name"]}"])' in md

    # It has no Scenario, so the requirement itself is the use-case node.
    uc_id = f"uc_{_slug(seeded_graph['req_actor'])}"
    assert f"{uc_id}[[" in md
    assert f"{actor_node} --> {uc_id}" in md

    # The opportunity-sourced requirement was NOT selected — its scenario
    # use-case must not appear.
    other_uc = f"uc_{_slug(seeded_graph['scenario'])}"
    assert other_uc not in md


# ─── Test C: --ids subset with both requirements ─────────────────────────────


def test_ids_subset_of_both(brain_root, seeded_graph):
    stdout, stderr, rc = _run_cli(
        brain_root, "--ids",
        f"{seeded_graph['req_opp']},{seeded_graph['req_actor']}",
    )
    assert rc == 0, stderr
    md = stdout

    # Both actors appear: the generic User (opp-sourced) and the real actor.
    assert 'actor_user(["User"])' in md
    assert f"actor_{_slug(seeded_graph['actor'])}([" in md
    # The opportunity requirement's scenario use-case appears.
    assert f"uc_{_slug(seeded_graph['scenario'])}[[" in md


# ─── Test D: an empty --source is valid-but-empty, exit 0 ────────────────────


def test_source_matching_nothing_is_empty_but_valid(brain_root):
    bogus = "dna:opportunity:" + _ulid("uc-never-authored")
    stdout, stderr, rc = _run_cli(brain_root, "--source", bogus)
    assert rc == 0, stderr
    md = stdout
    assert "### Use Cases" in md
    assert "flowchart LR" in md
    # A valid but node-less flowchart.
    assert "([" not in md
    assert "[[" not in md
    assert "-->" not in md
