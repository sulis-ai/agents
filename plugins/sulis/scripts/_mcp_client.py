"""Stdlib-only JSON-RPC client for the brain-runtime MCP (stdio transport).

The MCP-native persistence seam. The brain-runtime is an out-of-process stdio
JSON-RPC server (`brain-runtime-mcp` on PATH) that owns schema validation,
dependency-order (c4b lineage) checks and the on-disk `.jsonld` store. This
client drives it over a spawned subprocess so the marketplace side never
imports `brain_runtime` in-process — the coupling lives entirely at this
transport boundary (same discipline as the `EntityRepository` port).

Protocol (three frames on start-up, one request per tool call thereafter):

    initialize -> notifications/initialized -> tools/call ...

Tool results arrive as `result.content[0].text` — a JSON *string* the caller
must parse. The runtime signals a rejection two ways, both handled here:

  - transport level: the JSON-RPC `error` object, or `result.isError == true`;
  - domain level: the parsed text payload carries `isError: true` (schema /
    c4b lineage failure) or `valid: false` with a `violations` list.

`save` raises `MCPToolError` (carrying the joined violation messages) on any
rejection; `get` returns the stored instance or `None`; `validate` returns a
`(bool, list[dict])` pair. Use as a context manager so the subprocess is
started and torn down deterministically::

    with BrainRuntimeMCP(brain_root) as mcp:
        mcp.save("opportunity", opp)
        req = mcp.get("requirement", req_id)
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any


_SERVER_COMMAND = "brain-runtime-mcp"
_PROTOCOL_VERSION = "2025-06-18"


class MCPError(RuntimeError):
    """Transport-level failure — the server errored, died, or spoke garbage."""


class MCPToolError(RuntimeError):
    """A tool call the runtime rejected (schema or c4b-lineage violation).

    ``violations`` is the raw list of ``{"code", "message"}`` dicts the
    runtime returned (may be empty when only a top-level ``message`` is set);
    ``str(err)`` is the human-readable joined message the CLI surfaces.
    """

    def __init__(self, message: str, violations: list[dict] | None = None) -> None:
        super().__init__(message)
        self.violations = violations or []


def _is_error_payload(payload: Any) -> bool:
    """True when a parsed tool-result text payload signals a rejection."""
    if not isinstance(payload, dict):
        return False
    if payload.get("isError") is True:
        return True
    if payload.get("valid") is False:
        return True
    violations = payload.get("violations")
    return bool(violations)


def _error_message(payload: dict) -> str:
    """Best human-readable message from a rejection payload."""
    violations = payload.get("violations") or []
    messages = [v.get("message", "") for v in violations if isinstance(v, dict)]
    messages = [m for m in messages if m]
    if messages:
        return "; ".join(messages)
    return str(payload.get("message") or "entity rejected by brain-runtime")


class BrainRuntimeMCP:
    """A single brain-runtime MCP session bound to one brain root."""

    def __init__(self, brain_root: str | os.PathLike[str]) -> None:
        self._brain_root = str(Path(brain_root))
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 0

    # ── lifecycle ────────────────────────────────────────────────────────

    def __enter__(self) -> "BrainRuntimeMCP":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def start(self) -> None:
        env = {**os.environ, "BRAIN_RUNTIME_ROOT": self._brain_root}
        self._proc = subprocess.Popen(
            [_SERVER_COMMAND],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
            bufsize=1,
        )
        self._rpc(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "sulis-author-requirement", "version": "1.0.0"},
            },
        )
        self._notify("notifications/initialized", {})

    def close(self) -> None:
        if self._proc is None:
            return
        proc, self._proc = self._proc, None
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    # ── JSON-RPC plumbing ────────────────────────────────────────────────

    def _send(self, obj: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise MCPError("brain-runtime session is not started")
        self._proc.stdin.write(json.dumps(obj) + "\n")
        self._proc.stdin.flush()

    def _notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _rpc(self, method: str, params: dict) -> dict:
        if self._proc is None or self._proc.stdout is None:
            raise MCPError("brain-runtime session is not started")
        self._next_id += 1
        request_id = self._next_id
        self._send(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        )
        line = self._proc.stdout.readline()
        if not line:
            raise MCPError(
                f"brain-runtime closed the stream before answering {method!r}"
            )
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            raise MCPError(f"brain-runtime returned non-JSON: {line!r}") from exc
        if "error" in response:
            raise MCPError(f"brain-runtime error on {method!r}: {response['error']}")
        return response.get("result", {})

    def _call_tool(self, name: str, arguments: dict) -> tuple[dict, Any]:
        """Call a tool; return (raw_result, parsed_text_payload)."""
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        content = result.get("content") or []
        if not content or "text" not in content[0]:
            raise MCPError(f"tool {name!r} returned no text content: {result!r}")
        try:
            payload = json.loads(content[0]["text"])
        except json.JSONDecodeError as exc:
            raise MCPError(
                f"tool {name!r} returned non-JSON text: {content[0]['text']!r}"
            ) from exc
        return result, payload

    # ── entity operations ────────────────────────────────────────────────

    def save(self, entity_type: str, instance: dict) -> dict:
        """Persist an entity; raise ``MCPToolError`` if the runtime rejects it.

        Returns the runtime's success payload (``validated``/``c4b_ok`` flags).
        """
        result, payload = self._call_tool(
            "entities_save", {"entity_type": entity_type, "instance": instance}
        )
        if result.get("isError") or _is_error_payload(payload):
            message = (
                _error_message(payload)
                if isinstance(payload, dict)
                else "entity rejected by brain-runtime"
            )
            violations = payload.get("violations") if isinstance(payload, dict) else None
            raise MCPToolError(message, violations)
        return payload

    def get(self, entity_type: str, entity_id: str) -> dict | None:
        """Return the stored instance for ``entity_id`` or ``None`` if absent."""
        _result, payload = self._call_tool(
            "entities_get", {"entity_type": entity_type, "id": entity_id}
        )
        if isinstance(payload, dict) and payload.get("found"):
            return payload.get("entity")
        return None

    def validate(self, entity_type: str, instance: dict) -> tuple[bool, list[dict]]:
        """Validate an instance without persisting; return (valid, violations)."""
        _result, payload = self._call_tool(
            "entities_validate", {"entity_type": entity_type, "instance": instance}
        )
        violations = (
            payload.get("violations", []) if isinstance(payload, dict) else []
        )
        valid = isinstance(payload, dict) and payload.get("valid", not violations)
        return bool(valid), violations

    def query(
        self,
        entity_type: str,
        where: list[dict] | None = None,
        *,
        domain: str = "product-development",
    ) -> list[dict]:
        """Return every entity of ``entity_type`` matching every ``where`` clause.

        Thin wrapper over the ``entities_query`` MCP tool. ``where`` is a list of
        ``{"field", "op", "value"}`` clauses (op ∈ {eq, in, contains}); an empty
        or ``None`` list matches every instance of the type. Clauses are ANDed by
        the runtime.

        The runtime answers with a text payload shaped
        ``{"count": N, "entities": [...]}``; older/alternate builds may return
        ``{"results": [...]}`` or a bare JSON list. All three shapes are
        normalised to the list of instance dicts. Raises ``MCPToolError`` when the
        payload signals a rejection (bad field, unknown op).
        """
        result, payload = self._call_tool(
            "entities_query",
            {
                "entity_type": entity_type,
                "domain": domain,
                "where": where or [],
            },
        )
        if result.get("isError") or _is_error_payload(payload):
            message = (
                _error_message(payload)
                if isinstance(payload, dict)
                else "query rejected by brain-runtime"
            )
            violations = payload.get("violations") if isinstance(payload, dict) else None
            raise MCPToolError(message, violations)
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            entities = payload.get("entities")
            if entities is None:
                entities = payload.get("results")
            if isinstance(entities, list):
                return entities
        raise MCPError(
            f"entities_query returned an unexpected payload shape: {payload!r}"
        )
