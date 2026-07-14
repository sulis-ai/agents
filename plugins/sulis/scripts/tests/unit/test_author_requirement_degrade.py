"""The MCP-native author must DEGRADE, not crash, when the brain-runtime is
unreachable.

Authoring is a best-effort, non-blocking side-effect of the specify stage (the
host SRD write has already succeeded). If `brain-runtime-mcp` cannot be spawned
— e.g. it isn't installed on a consumer's machine — the CLI must return the
`{"ok": false, "error": ...}` envelope and exit 1, never a traceback.

This test runs REGARDLESS of whether the MCP is installed (it forces the
absence by stripping PATH), so it lives outside the integration skip-gate.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

_CLI = Path(__file__).resolve().parent.parent.parent / "sulis-author-requirement"


def test_degrades_to_error_envelope_when_brain_runtime_absent(tmp_path: Path) -> None:
    # A structurally-valid spec (per-req source → passes plan_spec without an
    # opportunity block), so failure can only come from the MCP session.
    spec = {
        "requirements": [
            {
                "statement": "The system shall persist a requirement.",
                "seed": "degrade-test",
                "source": "dna:opportunity:01ARZ3NDEKTSV4RRFFQ69G5FAV",
            }
        ]
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    # Empty PATH → the bare `brain-runtime-mcp` command cannot be resolved, so
    # Popen raises FileNotFoundError (an OSError) inside the client. python is
    # still invoked via its absolute path, so the CLI itself runs.
    env = {**os.environ, "PATH": ""}
    proc = subprocess.run(
        [sys.executable, str(_CLI), "--spec", str(spec_path),
         "--brain-root", str(tmp_path / ".brain")],
        capture_output=True, text=True, env=env, timeout=60,
    )

    assert proc.returncode == 1, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    envelope = json.loads(proc.stdout)
    assert envelope["ok"] is False
    assert "brain-runtime" in envelope["error"]
    assert "Traceback" not in proc.stderr
