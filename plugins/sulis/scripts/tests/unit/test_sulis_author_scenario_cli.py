"""Unit CLI tests for `sulis-author-scenario` (the /sulis:specify intake).

These cover the PURE surface — spec parsing, the assembled `--out` bundle, and
the acceptance oracle landing in the bundle — with NO brain-runtime dependency
(no `--emit`). The MCP-persistence path is exercised in
`tests/integration/test_author_scenario_cli.py`, skip-gated on brain-runtime-mcp.
"""

from __future__ import annotations

import json
from pathlib import Path

from _scenario_authoring import _ulid

_TENANT = "dna:tenant:6XBZ93FSHN5TRX8MCS5R66FNCM"


def _spec() -> dict:
    return {
        "name": "A signed-in user can pay with a saved card",
        "verifies": [f"dna:requirement:{_ulid('req-pay')}"],
        "exercises": f"dna:design:{_ulid('des-checkout')}",
        "tenant": _TENANT,
        "seed": "pay-with-saved-card",
        "acceptance": [
            {"args": [2, 3], "expect": 5, "coverage_class": "happy"},
            {"given": "x", "expect_raises": "TypeError", "coverage_class": "error"},
        ],
        "data_shape": "pure-compute",
        "steps": [
            {"instruction": "Sign in as a user with a saved card",
             "asserts": ["a session is established"]},
            {"instruction": "Pay with the saved card",
             "asserts": ["the response shows payment succeeded"]},
        ],
    }


class TestAuthorScenarioCli:
    def test_writes_bundle_with_acceptance_oracle(self, tmp_path: Path, run_tool) -> None:
        jpath = tmp_path / "journey.json"
        jpath.write_text(json.dumps(_spec()))
        out = tmp_path / "scenarios.jsonld"
        result = run_tool(
            "sulis-author-scenario", "--journey", str(jpath), "--out", str(out),
        )
        assert result.ok, f"stderr: {result.stderr!r}"
        d = result.data
        assert d["step_count"] == 2
        assert d["scenario_id"].startswith("dna:scenario:")
        assert d["workflow_id"].startswith("dna:workflow:")
        # bundle-only: no persistence requested
        assert d["emitted"] is None

        assert out.exists()
        bundle = json.loads(out.read_text())
        assert len(bundle["steps"]) == 2
        sc = bundle["scenarios"][0]
        # GAP 6: the executable acceptance oracle rode into the assembled entity,
        # verbatim, and the top-level data_shape too.
        assert sc["acceptance"] == _spec()["acceptance"]
        assert sc["data_shape"] == "pure-compute"
        # GAP 7: surface is never stamped.
        assert "surface" not in sc

    def test_without_emit_does_not_touch_the_brain(self, tmp_path: Path, run_tool) -> None:
        jpath = tmp_path / "journey.json"
        jpath.write_text(json.dumps(_spec()))
        result = run_tool(
            "sulis-author-scenario", "--journey", str(jpath),
            "--out", str(tmp_path / "b.jsonld"),
        )
        assert result.ok
        assert result.data["emitted"] is None

    def test_exercises_is_optional(self, tmp_path: Path, run_tool) -> None:
        # GAP 8: a spec with no `exercises` still authors — the key is dropped.
        spec = _spec()
        del spec["exercises"]
        jpath = tmp_path / "journey.json"
        jpath.write_text(json.dumps(spec))
        out = tmp_path / "b.jsonld"
        result = run_tool(
            "sulis-author-scenario", "--journey", str(jpath), "--out", str(out),
        )
        assert result.ok, f"stderr: {result.stderr!r}"
        bundle = json.loads(out.read_text())
        assert "exercises" not in bundle["scenarios"][0]

    def test_malformed_acceptance_item_errors(self, tmp_path: Path, run_tool) -> None:
        spec = _spec()
        spec["acceptance"] = [{"given": 1, "coverage_class": "happy"}]  # no oracle
        jpath = tmp_path / "journey.json"
        jpath.write_text(json.dumps(spec))
        result = run_tool(
            "sulis-author-scenario", "--journey", str(jpath),
            "--out", str(tmp_path / "b.jsonld"),
        )
        assert not result.ok
        assert "oracle" in result.error.lower()

    def test_missing_required_key_errors(self, tmp_path: Path, run_tool) -> None:
        jpath = tmp_path / "bad.json"
        jpath.write_text(json.dumps({"name": "x"}))
        result = run_tool("sulis-author-scenario", "--journey", str(jpath))
        assert not result.ok
        assert "missing required keys" in result.error

    def test_missing_file_errors(self, tmp_path: Path, run_tool) -> None:
        result = run_tool(
            "sulis-author-scenario", "--journey", str(tmp_path / "nope.json"),
        )
        assert not result.ok
        assert "not found" in result.error.lower()
