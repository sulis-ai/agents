"""Tests for the scenario-authoring assembler (the /sulis:specify intake).

A founder authors a verification journey in PLAIN ENGLISH (a list of numbered
steps, drafted from the SRD's acceptance criteria). `assemble_scenario_graph`
turns that into the IDEF0 graph underneath — a Scenario + a Workflow + its
Steps — with all the schema machinery the founder never sees. The acid test:
the assembled entities persist through the REAL emitters (validating against the
compiled Step/Workflow/Scenario schemas) without error.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from _entity_adapter_local import LocalFileEntityAdapter
from _scenario_authoring import (
    _ulid,
    assemble_scenario_graph,
    repoint_scenarios_exercises,
)

_TENANT = "dna:tenant:6XBZ93FSHN5TRX8MCS5R66FNCM"


def _ref(kind: str, seed: str) -> str:
    return f"dna:{kind}:{_ulid(seed)}"


def _journey() -> dict:
    return assemble_scenario_graph(
        name="A signed-in user can pay with a saved card",
        verifies=[_ref("requirement", "req-pay")],
        exercises=_ref("design", "des-checkout"),
        tenant=_TENANT,
        seed="pay-with-saved-card",
        steps=[
            {"instruction": "Sign in as a user with a saved card",
             "asserts": ["a session is established"]},
            {"instruction": "Pay with the saved card",
             "asserts": ["the response shows payment succeeded"]},
        ],
    )


class TestAssembleStructure:
    def test_returns_one_scenario_one_workflow_n_steps(self) -> None:
        g = _journey()
        assert len(g["scenarios"]) == 1
        assert len(g["workflows"]) == 1
        assert len(g["steps"]) == 2

    def test_scenario_journey_points_at_the_workflow(self) -> None:
        g = _journey()
        assert g["scenarios"][0]["journey"] == g["workflows"][0]["id"]
        assert g["scenarios"][0]["verifies"] == [_ref("requirement", "req-pay")]

    def test_workflow_references_steps_by_name_in_order(self) -> None:
        g = _journey()
        wf, steps = g["workflows"][0], g["steps"]
        names = [s["name"] for s in steps]
        assert wf["steps"] == names
        assert wf["initial_steps"] == [names[0]]
        assert wf["terminal_steps"] == [names[-1]]
        # linear transitions: s0 -> s1
        assert wf["transitions"] == [f"{names[0]} -> {names[1]}"]

    def test_step_names_are_globally_unique_namespaced(self) -> None:
        # two journeys with identical step wording must NOT collide on step names
        # (flat-store reconstruction resolves workflow.steps names → Step entities)
        # name-uniqueness is orthogonal to verifiability — opt out of the gate
        a = assemble_scenario_graph(
            name="A", verifies=[_ref("requirement", "rqa")], exercises=_ref("design", "da"),
            tenant=_TENANT, seed="journey-a",
            steps=[{"instruction": "Sign in"}, {"instruction": "Pay"}],
            require_verifiable=False,
        )
        b = assemble_scenario_graph(
            name="B", verifies=[_ref("requirement", "rqb")], exercises=_ref("design", "db"),
            tenant=_TENANT, seed="journey-b",
            steps=[{"instruction": "Sign in"}, {"instruction": "Pay"}],
            require_verifiable=False,
        )
        names_a = {s["name"] for s in a["steps"]}
        names_b = {s["name"] for s in b["steps"]}
        assert names_a.isdisjoint(names_b)
        # and the workflow references its own namespaced names
        assert a["workflows"][0]["steps"] == [s["name"] for s in a["steps"]]

    def test_verification_discriminator(self) -> None:
        g = _journey()
        wf = g["workflows"][0]
        assert wf["type"] == "review"
        assert wf["for_process"] == "verification"

    def test_plain_english_preserved_and_asserts_become_postconditions(self) -> None:
        g = _journey()
        s0 = g["steps"][0]
        assert "saved card" in s0["agent_instructions"].lower()
        assert g["steps"][1]["postconditions"] == ["the response shows payment succeeded"]
        # founder-authored journeys default to human-run (tool_ref deferred)
        assert s0["mechanism"] == "human"
        assert "tool_ref" not in s0


class TestVerifiabilityGate:
    """Journey-rigor #5 — a verification journey must be verifiable.

    A journey with no observable check is a description of clicks; it can report
    green while the feature is broken (the green-but-broken-login class). The
    gate is on by default at authoring time.
    """

    def test_journey_with_no_checks_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="observable check"):
            assemble_scenario_graph(
                name="no checks", verifies=[_ref("requirement", "r")],
                exercises=_ref("design", "d"), tenant=_TENANT, seed="nc",
                steps=[{"instruction": "Sign in"}, {"instruction": "Land somewhere"}],
            )

    def test_unobservable_outcome_is_rejected(self) -> None:
        # has a check mid-journey, but the OUTCOME (final step) isn't observable
        with pytest.raises(ValueError, match="outcome"):
            assemble_scenario_graph(
                name="blind outcome", verifies=[_ref("requirement", "r")],
                exercises=_ref("design", "d"), tenant=_TENANT, seed="bo",
                steps=[
                    {"instruction": "Sign in", "asserts": ["a session is established"]},
                    {"instruction": "Do the thing"},  # no assert on the outcome
                ],
            )

    def test_verifiable_journey_passes(self) -> None:
        g = assemble_scenario_graph(
            name="verifiable", verifies=[_ref("requirement", "r")],
            exercises=_ref("design", "d"), tenant=_TENANT, seed="ok",
            steps=[
                {"instruction": "Sign in", "asserts": ["a session is established"]},
                {"instruction": "See the dashboard", "asserts": ["the dashboard is shown"]},
            ],
        )
        assert g["steps"][-1]["postconditions"] == ["the dashboard is shown"]

    def test_opt_out_allows_checkless_journey(self) -> None:
        # the escape hatch for structural tests orthogonal to verifiability
        g = assemble_scenario_graph(
            name="structural", verifies=[_ref("requirement", "r")],
            exercises=_ref("design", "d"), tenant=_TENANT, seed="so",
            steps=[{"instruction": "Sign in"}], require_verifiable=False,
        )
        assert len(g["steps"]) == 1


class TestRepointExercises:
    def test_repoints_every_scenario_to_the_real_design(self) -> None:
        g = _journey()
        placeholder = g["scenarios"][0]["exercises"]
        real_design = f"dna:design:{_ulid('real-checkout-design')}"
        assert placeholder != real_design

        out = repoint_scenarios_exercises(g, real_design)
        assert all(s["exercises"] == real_design for s in out["scenarios"])
        # workflows + steps untouched; inputs not mutated
        assert out["workflows"] == g["workflows"]
        assert g["scenarios"][0]["exercises"] == placeholder  # original unchanged

    def test_repointed_scenario_still_validates(self, tmp_path: Path) -> None:
        g = _journey()
        real_design = f"dna:design:{_ulid('real-design')}"
        out = repoint_scenarios_exercises(g, real_design)
        adapter = LocalFileEntityAdapter(
            base_dir=tmp_path / ".brain" / "instances", domain="product-development"
        )
        adapter.save("scenario", out["scenarios"][0])  # must not raise

    def test_empty_design_raises(self) -> None:
        with pytest.raises(ValueError):
            repoint_scenarios_exercises(_journey(), "")


class TestAssembledEntitiesValidate:
    """The acid test: assembled entities persist through the real schema-
    validating adapters without error."""

    def test_steps_and_workflow_persist_under_foundation(self, tmp_path: Path) -> None:
        g = _journey()
        adapter = LocalFileEntityAdapter(
            base_dir=tmp_path / ".brain" / "instances", domain="foundation"
        )
        for step in g["steps"]:
            adapter.save("step", step)        # raises EntityValidationError on bad shape
        adapter.save("workflow", g["workflows"][0])
        wf_id = g["workflows"][0]["id"].rsplit(":", 1)[-1]
        assert (tmp_path / ".brain" / "instances" / "foundation" / "workflow"
                / f"{wf_id}.jsonld").exists()

    def test_scenario_persists_under_product_development(self, tmp_path: Path) -> None:
        g = _journey()
        adapter = LocalFileEntityAdapter(
            base_dir=tmp_path / ".brain" / "instances", domain="product-development"
        )
        adapter.save("scenario", g["scenarios"][0])
        sc_id = g["scenarios"][0]["id"].rsplit(":", 1)[-1]
        assert (tmp_path / ".brain" / "instances" / "product-development" / "scenario"
                / f"{sc_id}.jsonld").exists()


class TestSurfaceTag:
    """GAP 7 — `surface` is a LOCAL authoring hint, NEVER a Scenario field.

    The runtime Scenario schema has `unevaluatedProperties:false` and no
    `surface` property, so stamping it makes the entity un-persistable (the
    dogfood rejection). The closed-enum guard (ui | tool) is retained so a typo
    still fails loud at authoring, but the value must never appear on the node.
    """

    def _surface_journey(self, surface: str | None) -> dict:
        kwargs: dict = dict(
            name="A user can run a tool against the brain",
            verifies=[_ref("requirement", "req-tool")],
            exercises=_ref("design", "des-tool"),
            tenant=_TENANT,
            seed="tool-surface-journey",
            steps=[
                {"instruction": "Invoke the tool",
                 "asserts": ["the tool returns a result"]},
            ],
        )
        if surface is not None:
            kwargs["surface"] = surface
        return assemble_scenario_graph(**kwargs)

    def test_surface_is_never_stamped_on_the_scenario(self, tmp_path: Path) -> None:
        # even when a surface is supplied it must NOT land on the entity, and the
        # surface-free scenario still validates through the real adapter.
        g = self._surface_journey("tool")
        assert "surface" not in g["scenarios"][0]
        adapter = LocalFileEntityAdapter(
            base_dir=tmp_path / ".brain" / "instances", domain="product-development"
        )
        adapter.save("scenario", g["scenarios"][0])  # must not raise

    def test_surface_absent_by_default(self) -> None:
        g = self._surface_journey(None)
        assert "surface" not in g["scenarios"][0]

    def test_seed_stability_preserved(self) -> None:
        # the same seed yields an identical scenario id whether or not a surface
        # is supplied — surface must not feed any _ulid seed.
        without = self._surface_journey(None)
        with_tool = self._surface_journey("tool")
        assert without["scenarios"][0]["id"] == with_tool["scenarios"][0]["id"]
        assert without["workflows"][0]["id"] == with_tool["workflows"][0]["id"]
        assert [s["id"] for s in without["steps"]] == [
            s["id"] for s in with_tool["steps"]
        ]

    def test_invalid_surface_is_rejected(self) -> None:
        # the guard is a closed enum (ui | tool); anything else is a typo — fail
        # loud at authoring even though the value is never persisted.
        with pytest.raises(ValueError, match="surface"):
            self._surface_journey("api")


class TestAcceptanceOracle:
    """GAP 6 — the executable acceptance oracle. When the journey spec supplies
    `acceptance`, the assembled Scenario carries it VERBATIM so the change engine
    can read it back and RUN the scenario. Absent => journey-only (no key)."""

    def _journey_with(self, acceptance=None, data_shape=None) -> dict:
        kwargs: dict = dict(
            name="add(a, b) returns the sum",
            verifies=[_ref("requirement", "req-add")],
            exercises=_ref("design", "des-add"),
            tenant=_TENANT,
            seed="add-oracle-journey",
            steps=[{"instruction": "Call add", "asserts": ["it returns the sum"]}],
        )
        if acceptance is not None:
            kwargs["acceptance"] = acceptance
        if data_shape is not None:
            kwargs["data_shape"] = data_shape
        return assemble_scenario_graph(**kwargs)

    def test_no_acceptance_leaves_the_key_off(self) -> None:
        # a journey-only scenario stays valid — acceptance is additive-optional.
        g = self._journey_with()
        assert "acceptance" not in g["scenarios"][0]
        assert "data_shape" not in g["scenarios"][0]

    def test_value_and_exception_oracles_pass_through_verbatim(self) -> None:
        acceptance = [
            {"args": [2, 3], "expect": 5, "coverage_class": "happy"},
            {"given": "x", "expect_raises": "TypeError", "coverage_class": "error"},
        ]
        g = self._journey_with(acceptance=acceptance, data_shape="pure-compute")
        sc = g["scenarios"][0]
        assert sc["acceptance"] == acceptance  # verbatim, no key dropped
        assert sc["data_shape"] == "pure-compute"

    def test_property_oracle_passes_through_verbatim(self) -> None:
        # a property oracle (deterministic, round-trip, ...) with its metadata is
        # NOT one the tool cherry-picks — every key survives the pass-through.
        acceptance = [
            {"given": 5, "property": "deterministic", "coverage_class": "happy"},
            {"given": [1, 2], "property": "round-trip", "inverse": "reverse",
             "domain": "lists", "max_examples": 50},
        ]
        g = self._journey_with(acceptance=acceptance)
        assert g["scenarios"][0]["acceptance"] == acceptance

    def test_side_effect_oracle_keys_survive(self) -> None:
        acceptance = [
            {"given": {"k": "v"}, "expect": "v", "reader": "read_back",
             "store_arg": "store", "fixture": {"seed.txt": "hello"}},
        ]
        g = self._journey_with(acceptance=acceptance)
        assert g["scenarios"][0]["acceptance"] == acceptance

    def test_empty_acceptance_list_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            self._journey_with(acceptance=[])

    def test_item_with_no_oracle_is_rejected(self) -> None:
        # none of expect / expect_raises / property => the schema's anyOf floor.
        with pytest.raises(ValueError, match="oracle"):
            self._journey_with(acceptance=[{"given": 1, "coverage_class": "happy"}])


class TestExercisesOptional:
    """GAP 8 — `exercises` is optional. A scenario authored before its Design
    exists carries no exercises; it must NOT be forced to a synthetic ref."""

    def _journey(self, exercises=None) -> dict:
        kwargs: dict = dict(
            name="a scenario without a design yet",
            verifies=[_ref("requirement", "req-noex")],
            tenant=_TENANT,
            seed="no-exercises-journey",
            steps=[{"instruction": "Do the thing", "asserts": ["it worked"]}],
        )
        if exercises is not None:
            kwargs["exercises"] = exercises
        return assemble_scenario_graph(**kwargs)

    def test_exercises_absent_when_not_supplied(self) -> None:
        # Structural only: `exercises` is optional in the CANONICAL schema, so a
        # scenario without it is well-formed. (Not asserted through the LOCAL
        # adapter here — the vendored compiled schema still lists exercises as
        # required and is out of scope to touch; the canonical round-trip is
        # proven in tests/integration/test_author_scenario_cli.py against the
        # real brain-runtime MCP.)
        g = self._journey()
        assert "exercises" not in g["scenarios"][0]

    def test_exercises_stamped_when_supplied(self) -> None:
        design = _ref("design", "real-design")
        g = self._journey(exercises=design)
        assert g["scenarios"][0]["exercises"] == design


def test_single_step_journey_has_no_transitions_issue(tmp_path: Path) -> None:
    # a 1-step journey: terminal==initial, transitions may be empty BUT schema
    # requires minItems:1 on transitions — assembler must emit a self/sentinel edge.
    g = assemble_scenario_graph(
        name="health check", verifies=[_ref("requirement", "req-health")],
        exercises=_ref("design", "des-health"), tenant=_TENANT, seed="hc",
        steps=[{"instruction": "Hit the health endpoint", "asserts": ["200 OK"]}],
    )
    adapter = LocalFileEntityAdapter(
        base_dir=tmp_path / ".brain" / "instances", domain="foundation"
    )
    adapter.save("workflow", g["workflows"][0])  # must not raise (transitions minItems:1)
