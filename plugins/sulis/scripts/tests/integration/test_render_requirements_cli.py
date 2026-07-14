"""Integration tests for ``sulis-render-requirements`` — the Markdown
projection of authored Requirement entities.

These drive the REAL ``brain-runtime-mcp`` stdio server against a per-test temp
brain root (schema + c4b-lineage validation is the runtime's own, no mocks):
requirements are authored through the same MCP path the CLI reads back, then the
CLI renders them and the resulting Markdown is asserted.

Gated: skipped when ``brain-runtime-mcp`` is not on PATH or the canonical
vendored schemas dir is absent — the same availability contract the CLI needs
at runtime.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_SCRIPTS_DIR = _HERE.parent.parent  # plugins/sulis/scripts
_CLI = _SCRIPTS_DIR / "sulis-render-requirements"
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
from _requirement_emission import (  # noqa: E402
    _deterministic_ulid_from,
    compose_requirement_from_idea,
)


def _load_cli_module():
    """Import the extension-less CLI script as a module (for the unit test)."""
    spec = importlib.util.spec_from_loader(
        "sulis_render_requirements",
        importlib.machinery.SourceFileLoader(
            "sulis_render_requirements", str(_CLI)
        ),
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
def seeded_opportunity(brain_root: Path) -> str:
    """Seed Tenant + Product + Opportunity so authored requirements have a real
    source to trace to. Returns the opportunity ref."""
    tenant_id = "dna:tenant:" + _deterministic_ulid_from("render:tenant")
    product_id = "dna:product:" + _deterministic_ulid_from("render:product")
    opp_id = "dna:opportunity:" + _deterministic_ulid_from("render:opp")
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
        mcp.save("opportunity", {
            "id": opp_id, "for_product": product_id,
            "job_statement": "When a need is raised I want it captured.",
            "state": "hypothesis", "sys_status": "active",
        })
    return opp_id


# The three requirements authored for every test: two functional (driver +
# standard significance, to prove intra-section ordering) and one NFR.
def _requirement_specs(source: str) -> list[dict]:
    return [
        {
            "statement": "The system shall persist a requirement.",
            "seed": "render-req-func-standard",
            "priority": "should",
            "acceptance_criteria": ["a saved instance reads back"],
            "axis": "functional",
            "level": "system",
            "significance": "standard",
        },
        {
            "statement": "The system shall reject an orphan requirement.",
            "seed": "render-req-func-driver",
            "priority": "must",
            "acceptance_criteria": ["no dangling source is accepted"],
            "axis": "functional",
            "level": "system",
            "significance": "driver",
        },
        {
            "statement": "The system shall answer within 200ms.",
            "seed": "render-req-nfr",
            "priority": "must",
            "acceptance_criteria": ["p95 latency under 200ms"],
            "axis": "standard",
            "level": "system",
            "significance": "driver",
        },
    ]


@pytest.fixture
def authored_requirements(brain_root: Path, seeded_opportunity: str) -> dict:
    """Author the three requirements into the temp brain via the same MCP path
    the CLI reads. Returns {"source": opp_id, "ids": [func_std, func_driver, nfr]}."""
    ids: list[str] = []
    with BrainRuntimeMCP(brain_root) as mcp:
        for spec in _requirement_specs(seeded_opportunity):
            req = compose_requirement_from_idea(
                statement=spec["statement"],
                source=seeded_opportunity,
                seed=spec["seed"],
                priority=spec["priority"],
                acceptance_criteria=spec["acceptance_criteria"],
                axis=spec["axis"],
                level=spec["level"],
                significance=spec["significance"],
            )
            mcp.save("requirement", req)
            ids.append(req["id"])
    return {"source": seeded_opportunity, "ids": ids}


def _run_cli(brain_root: Path, *cli_args: str) -> tuple[str, str, int]:
    """Run the CLI as a subprocess; return (stdout, stderr, rc)."""
    proc = subprocess.run(
        [sys.executable, str(_CLI), "--brain-root", str(brain_root), *cli_args],
        capture_output=True, text=True, timeout=120,
    )
    return proc.stdout, proc.stderr, proc.returncode


# ─── Test A: --source renders all three, ordered, headed, commented ──────────


def test_source_renders_all_three(brain_root, authored_requirements):
    source = authored_requirements["source"]
    func_std, func_driver, nfr = authored_requirements["ids"]

    stdout, stderr, rc = _run_cli(brain_root, "--source", source)
    assert rc == 0, stderr
    md = stdout

    # Both headers present.
    assert "### Functional Requirements" in md
    assert "### Non-Functional Requirements" in md

    # All three statements rendered.
    assert "The system shall persist a requirement." in md
    assert "The system shall reject an orphan requirement." in md
    assert "The system shall answer within 200ms." in md

    # Each block carries its dna:requirement: id in an HTML comment.
    for req_id in (func_std, func_driver, nfr):
        assert f"<!-- {req_id} -->" in md

    # The NFR sits under the Non-Functional header, not the Functional one.
    func_section, nfr_section = md.split("### Non-Functional Requirements", 1)
    assert nfr in nfr_section
    assert nfr not in func_section
    assert func_std in func_section and func_driver in func_section

    # Functional ordering: the driver-significance requirement sorts before the
    # standard-significance one.
    assert func_section.index(func_driver) < func_section.index(func_std)

    # Numbering: FR1 before FR2, and the NFR is NFR1.
    assert func_section.index("**FR1**") < func_section.index("**FR2**")
    assert "**NFR1**" in nfr_section


# ─── Test B: --ids renders exactly the requested subset ──────────────────────


def test_ids_renders_subset(brain_root, authored_requirements):
    func_std, func_driver, nfr = authored_requirements["ids"]

    # Ask for only the two functional requirements.
    stdout, stderr, rc = _run_cli(
        brain_root, "--ids", f"{func_std},{func_driver}"
    )
    assert rc == 0, stderr
    md = stdout

    assert f"<!-- {func_std} -->" in md
    assert f"<!-- {func_driver} -->" in md
    # The NFR was not requested — it must not appear.
    assert f"<!-- {nfr} -->" not in md
    assert "The system shall answer within 200ms." not in md
    # Its subsection is still structurally present but empty.
    assert "### Non-Functional Requirements" in md
    assert "_(none yet)_" in md


# ─── Test C: a --source matching nothing renders an empty-but-valid section ──


def test_source_matching_nothing_is_empty_but_valid(brain_root):
    bogus = "dna:opportunity:" + _deterministic_ulid_from("render-never-authored")
    stdout, stderr, rc = _run_cli(brain_root, "--source", bogus)
    assert rc == 0, stderr
    md = stdout
    assert "### Functional Requirements" in md
    assert "### Non-Functional Requirements" in md
    # Both subsections carry the empty note.
    assert md.count("_(none yet)_") == 2


# ─── Test D (unit, no MCP): the pure render function ─────────────────────────


def test_render_markdown_pure_sort_and_partition():
    module = _load_cli_module()
    requirements = [
        {
            "id": "dna:requirement:AAAAAAAAAAAAAAAAAAAAAAAAAA",
            "statement": "Functional standard.",
            "priority": "should", "level": "system",
            "significance": "standard", "axis": "functional",
            "acceptance_criteria": ["ac-func-standard"],
            "source": "dna:opportunity:0000000000000000ZZZZZZ",
            "sys_status": "active",
        },
        {
            "id": "dna:requirement:BBBBBBBBBBBBBBBBBBBBBBBBBB",
            "statement": "Functional driver.",
            "priority": "must", "level": "system",
            "significance": "driver", "axis": "functional",
            "acceptance_criteria": ["ac-func-driver"],
            "source": "dna:opportunity:0000000000000000ZZZZZZ",
            "sys_status": "active",
        },
        {
            "id": "dna:requirement:CCCCCCCCCCCCCCCCCCCCCCCCCC",
            "statement": "Non-functional one.",
            "priority": "must", "level": "system",
            "significance": "driver", "axis": "standard",
            "acceptance_criteria": ["ac-nfr"],
            "source": "dna:opportunity:0000000000000000ZZZZZZ",
            "sys_status": "active",
        },
        {
            "id": "dna:requirement:DDDDDDDDDDDDDDDDDDDDDDDDDD",
            "statement": "Inactive, must be skipped.",
            "priority": "must", "axis": "functional",
            "significance": "driver",
            "source": "dna:opportunity:0000000000000000ZZZZZZ",
            "sys_status": "archived",
        },
    ]
    md = module.render_markdown(requirements)

    # Inactive entity skipped entirely.
    assert "Inactive, must be skipped." not in md
    assert "DDDDDDDDDDDDDDDDDDDDDDDDDD" not in md

    # Partition: NFR under the NFR header only.
    func_section, nfr_section = md.split("### Non-Functional Requirements", 1)
    assert "Non-functional one." in nfr_section
    assert "Non-functional one." not in func_section

    # Driver sorts before standard within the functional subsection.
    assert func_section.index("Functional driver.") < func_section.index(
        "Functional standard."
    )
    # Driver is FR1.
    assert "- **FR1** — Functional driver.  " in func_section
    assert "- **FR2** — Functional standard.  " in func_section
    assert "- **NFR1** — Non-functional one.  " in nfr_section

    # Meta line, acceptance sub-list, traces-to, and id comment all present.
    assert "priority: must · level: system · significance: driver" in func_section
    assert "  Acceptance:" in md
    assert "    - ac-func-driver" in md
    assert "Traces to: ZZZZZZ" in md
    assert "<!-- dna:requirement:BBBBBBBBBBBBBBBBBBBBBBBBBB -->" in func_section


def test_render_markdown_empty_is_valid():
    module = _load_cli_module()
    md = module.render_markdown([])
    assert "### Functional Requirements" in md
    assert "### Non-Functional Requirements" in md
    assert md.count("_(none yet)_") == 2
