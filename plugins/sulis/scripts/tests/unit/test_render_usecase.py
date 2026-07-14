"""Unit tests for the pure use-case renderer in ``sulis-render-usecase``.

The use-case diagram is a derived VIEW of the actor + scenario + requirement
graph — no new entity. ``render_usecase_markdown`` is the pure (no-I/O) core:
given the assembled actors, use-cases, and edges it emits a deterministic
mermaid ``flowchart LR`` section. These tests pin the node shapes (actor =
stadium ``([ ])``, use-case = subroutine ``[[ ]]``), the stable ordering (by
node id), de-duplication, and the empty-but-valid case — none of which need the
brain-runtime MCP.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SCRIPTS_DIR = _HERE.parent.parent  # plugins/sulis/scripts
_CLI = _SCRIPTS_DIR / "sulis-render-usecase"


def _load_cli_module():
    """Import the extension-less CLI script as a module for unit testing."""
    spec = importlib.util.spec_from_loader(
        "sulis_render_usecase",
        importlib.machinery.SourceFileLoader("sulis_render_usecase", str(_CLI)),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_render_structure_shapes_and_edges():
    module = _load_cli_module()
    actors = [
        {"id": "actor_ZZZ", "label": "Zoe"},
        {"id": "actor_AAA", "label": "Alice"},
    ]
    usecases = [
        {"id": "uc_MMM", "label": "Capture a need"},
        {"id": "uc_BBB", "label": "Review a claim"},
    ]
    edges = [
        {"from": "actor_ZZZ", "to": "uc_MMM"},
        {"from": "actor_AAA", "to": "uc_BBB"},
    ]
    md = module.render_usecase_markdown(actors, usecases, edges)

    # Section header + a valid mermaid flowchart fence.
    assert "### Use Cases" in md
    assert "```mermaid" in md
    assert "flowchart LR" in md
    assert md.count("```") == 2  # opening + closing fence

    # Actor nodes are stadium nodes ([ ]); use-cases are subroutine nodes [[ ]].
    assert 'actor_AAA(["Alice"])' in md
    assert 'actor_ZZZ(["Zoe"])' in md
    assert 'uc_BBB[["Review a claim"]]' in md
    assert 'uc_MMM[["Capture a need"]]' in md

    # Edges are actor --> use-case.
    assert "actor_ZZZ --> uc_MMM" in md
    assert "actor_AAA --> uc_BBB" in md


def test_stable_ordering_by_id():
    module = _load_cli_module()
    actors = [{"id": "actor_ZZZ", "label": "Zoe"}, {"id": "actor_AAA", "label": "Alice"}]
    usecases = [{"id": "uc_ZZZ", "label": "Z uc"}, {"id": "uc_AAA", "label": "A uc"}]
    edges = [{"from": "actor_ZZZ", "to": "uc_ZZZ"}, {"from": "actor_AAA", "to": "uc_AAA"}]
    md = module.render_usecase_markdown(actors, usecases, edges)

    # Actors sorted by id: AAA before ZZZ.
    assert md.index("actor_AAA([") < md.index("actor_ZZZ([")
    # Use-cases sorted by id: AAA before ZZZ.
    assert md.index("uc_AAA[[") < md.index("uc_ZZZ[[")
    # Edges sorted by (from, to): the AAA edge precedes the ZZZ edge.
    assert md.index("actor_AAA --> uc_AAA") < md.index("actor_ZZZ --> uc_ZZZ")


def test_deduplicates_nodes_and_edges():
    module = _load_cli_module()
    actors = [{"id": "actor_AAA", "label": "Alice"}, {"id": "actor_AAA", "label": "Alice"}]
    usecases = [{"id": "uc_BBB", "label": "Do a thing"}, {"id": "uc_BBB", "label": "Do a thing"}]
    edges = [{"from": "actor_AAA", "to": "uc_BBB"}, {"from": "actor_AAA", "to": "uc_BBB"}]
    md = module.render_usecase_markdown(actors, usecases, edges)

    assert md.count('actor_AAA(["Alice"])') == 1
    assert md.count('uc_BBB[["Do a thing"]]') == 1
    assert md.count("actor_AAA --> uc_BBB") == 1


def test_empty_selection_is_valid_but_empty():
    module = _load_cli_module()
    md = module.render_usecase_markdown([], [], [])
    assert "### Use Cases" in md
    assert "```mermaid" in md
    assert "flowchart LR" in md
    assert md.count("```") == 2
    # No node or edge lines.
    assert "([" not in md
    assert "[[" not in md
    assert "-->" not in md


def test_labels_with_special_chars_are_quoted_safely():
    module = _load_cli_module()
    actors = [{"id": "actor_AAA", 'label': 'A "quoted" [name]'}]
    usecases = [{"id": "uc_BBB", "label": "Line1\nLine2"}]
    edges = [{"from": "actor_AAA", "to": "uc_BBB"}]
    md = module.render_usecase_markdown(actors, usecases, edges)
    # Double quotes inside the label are neutralised so the mermaid quoting holds.
    assert '"' not in md.split('actor_AAA(["', 1)[1].split('"])', 1)[0]
    # Newlines are collapsed to a single line.
    assert "uc_BBB" in md
    assert "\nLine2" not in md.split("uc_BBB", 1)[1].split("\n", 1)[0] + ""
