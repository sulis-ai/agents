"""Integration tests for ``sulis-author-requirement`` — the MCP-native
Requirement authoring CLI.

These drive the REAL ``brain-runtime-mcp`` stdio server against a per-test temp
brain root (so schema + c4b-lineage validation is the runtime's own, no mocks),
and assert the persisted instances read back with their rich fields intact.

Gated: skipped when ``brain-runtime-mcp`` is not on PATH or the canonical
vendored schemas dir is absent — the same availability contract the CLI needs
at runtime.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_SCRIPTS_DIR = _HERE.parent.parent  # plugins/sulis/scripts
_CLI = _SCRIPTS_DIR / "sulis-author-requirement"
_SCHEMAS_DIR = Path(
    "/Users/iain/dev/repos/plugins/plugins/sulis-brain/schemas"
)

if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# Availability gate — module-level skip.
_MISSING_MCP = shutil.which("brain-runtime-mcp") is None
_MISSING_SCHEMAS = not _SCHEMAS_DIR.is_dir()
pytestmark = pytest.mark.skipif(
    _MISSING_MCP or _MISSING_SCHEMAS,
    reason="requires brain-runtime-mcp on PATH and the canonical schemas dir",
)

from _mcp_client import BrainRuntimeMCP  # noqa: E402
from _requirement_emission import _deterministic_ulid_from  # noqa: E402


def _load_cli_module():
    """Import the extension-less CLI script as a module (for the unit test)."""
    spec = importlib.util.spec_from_loader(
        "sulis_author_requirement",
        importlib.machinery.SourceFileLoader("sulis_author_requirement", str(_CLI)),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
def seeded_product(brain_root: Path) -> str:
    """Seed a Tenant + Product so a minted Opportunity's for_product resolves.

    Returns the product ref. Uses the same MCP path the CLI uses, in
    dependency order (tenant before product).
    """
    tenant_id = "dna:tenant:" + _deterministic_ulid_from("test:tenant")
    product_id = "dna:product:" + _deterministic_ulid_from("test:product")
    with BrainRuntimeMCP(brain_root) as mcp:
        mcp.save("tenant", {
            "id": tenant_id, "name": "Test Co", "kind": "company",
            "state": "active", "sys_status": "active",
        })
        mcp.save("product", {
            "id": product_id, "name": "Test Product",
            "belongs_to_tenant": tenant_id, "state": "active",
            "sys_status": "active",
        })
    return product_id


def _run_cli(spec: dict, brain_root: Path, tmp_path: Path) -> tuple[dict, int]:
    """Write the spec, run the CLI as a subprocess, return (envelope, rc)."""
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(_CLI), "--spec", str(spec_path),
         "--brain-root", str(brain_root)],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.stdout.strip(), f"no stdout; stderr={proc.stderr!r}"
    return json.loads(proc.stdout), proc.returncode


def _mint_spec(product_id: str) -> dict:
    return {
        "opportunity": {
            "for_product": product_id,
            "job_statement": "When a need is raised, I want it captured, so I "
                             "can act on it later.",
            "evidence": ["conversations lose scoped-out ideas"],
            "impact": "a durable why-rooted backlog",
            "state": "validated",
            "seed": "author-req-test-opportunity",
        },
        "requirements": [
            {
                "statement": "The system shall persist a requirement through "
                             "the brain-runtime.",
                "priority": "must",
                "verification_method": "test",
                "acceptance_criteria": ["a saved instance reads back"],
                "axis": "functional",
                "level": "system",
                "significance": "driver",
                "seed": "author-req-test-req-1",
            },
            {
                "statement": "The system shall reject an orphan requirement.",
                "priority": "should",
                "verification_method": "inspection",
                "acceptance_criteria": ["no dangling source is accepted"],
                "axis": "standard",
                "level": "stakeholder",
                "significance": "standard",
                "seed": "author-req-test-req-2",
            },
        ],
    }


# ─── Test 1: mint + author rich requirements ─────────────────────────────────


def test_mint_and_author_rich_requirements(brain_root, seeded_product, tmp_path):
    env, rc = _run_cli(_mint_spec(seeded_product), brain_root, tmp_path)
    assert rc == 0, env
    assert env["ok"] is True, env
    assert env["data"]["counts"]["requirements"] == 2
    assert env["data"]["counts"]["opportunity_minted"] == 1
    opp_id = env["data"]["opportunity_id"]
    assert opp_id.startswith("dna:opportunity:"), opp_id

    returned = env["data"]["requirements"]
    assert len(returned) == 2

    # Read each requirement back and assert the rich fields + real source.
    with BrainRuntimeMCP(brain_root) as mcp:
        r1 = mcp.get("requirement", returned[0]["id"])
        r2 = mcp.get("requirement", returned[1]["id"])
    assert r1 is not None and r2 is not None
    assert r1["source"] == opp_id
    assert r1["axis"] == "functional"
    assert r1["level"] == "system"
    assert r1["significance"] == "driver"
    assert r2["source"] == opp_id
    assert r2["axis"] == "standard"
    assert r2["level"] == "stakeholder"


# ─── Test 2: idempotency ─────────────────────────────────────────────────────


def test_idempotent_rerun(brain_root, seeded_product, tmp_path):
    spec = _mint_spec(seeded_product)
    env1, rc1 = _run_cli(spec, brain_root, tmp_path)
    env2, rc2 = _run_cli(spec, brain_root, tmp_path)
    assert rc1 == 0 and rc2 == 0, (env1, env2)
    assert env1["ok"] and env2["ok"]

    # Same ids both runs.
    ids1 = [r["id"] for r in env1["data"]["requirements"]]
    ids2 = [r["id"] for r in env2["data"]["requirements"]]
    assert ids1 == ids2
    assert env1["data"]["opportunity_id"] == env2["data"]["opportunity_id"]

    # Opportunity minted once, not twice.
    assert env1["data"]["counts"]["opportunity_minted"] == 1
    assert env2["data"]["counts"]["opportunity_minted"] == 0

    # Exactly one opportunity instance on disk.
    opp_dir = brain_root / "instances" / "product-development" / "opportunity"
    assert len(list(opp_dir.glob("*.jsonld"))) == 1


# ─── Test 3: dangling source is rejected ─────────────────────────────────────


def test_dangling_source_rejected(brain_root, tmp_path):
    bogus = "dna:opportunity:" + _deterministic_ulid_from("nope-never-minted")
    spec = {
        "requirements": [
            {
                "statement": "The system shall dangle.",
                "priority": "must",
                "verification_method": "test",
                "acceptance_criteria": ["should never persist"],
                "seed": "dangling-req",
                "source": bogus,
            }
        ]
    }
    env, rc = _run_cli(spec, brain_root, tmp_path)
    assert rc == 1, env
    assert env["ok"] is False, env
    error = env["error"].lower()
    assert "dangling" in error or "c4b" in error or "no such instance" in error, env


# ─── Test 4 (unit, no MCP): parser rejects a sourceless requirement ─────────


def test_parser_rejects_sourceless_requirement():
    module = _load_cli_module()
    spec = {
        "requirements": [
            {"statement": "The system shall have no source.", "seed": "x"}
        ]
    }
    with pytest.raises(module.SpecError):
        module.plan_spec(spec)
