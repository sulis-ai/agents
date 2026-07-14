---
name: specify
description: "Writes down what a piece of work should do, at the right depth."
user_invocable: true
standards:
  input: [REFERENTIAL_INTEGRITY_STANDARD]
  processing: [CRITICAL_THINKING_STANDARD, DECOMPOSITION_PROCEDURE]
  output: [CRITICAL_THINKING_STANDARD, COACHING_STANDARD, TONE_STANDARD]
register:
  founder_mode: default
  technical_mode:
    shape: json_envelope
    triggers: [intent, --raw, /sulis:jargon]
verification_spiral:
  tier: standard
  template_base: STANDARD_TIER_DEFAULT
related_skills:
  - relationship: depends_on
    skill: ../../scripts/_specify_classifier.py
    notes: deterministic depth classifier (file count + primitive + founder-facing → lite/standard/deep)
  - relationship: depends_on
    skill: ../../scripts/_wpxlib.py
    notes: resolve_current_change() reads SULIS_CHANGE_ID → change manifest (primitive, intent, branch, worktree)
  - relationship: related_to
    skill: ../change/SKILL.md
    notes: change start opens the workspace; specify is the first stage inside it
  - relationship: related_to
    skill: ../draft-architecture/SKILL.md
    notes: design reads the SPEC.md this skill produces; design is optional after a lite spec
  - relationship: related_to
    skill: ../index-specifications/SKILL.md
    notes: a deep spec lands a .specifications/{name}/ folder this skill can index
  - relationship: optional_input
    skill: ../../references/founder-facing-conventions.md
    notes: Audience=founder-facing; Rules 1-6 apply (echo-before-act, dual-register)
  - relationship: optional_input
    skill: ../../references/change-primitives.md
    notes: the change's primitive is one of the classifier's signals
---

# /sulis:specify — write down what the work should do

## Conclusion (lead with the answer)

`/sulis:specify` captures what a piece of work should do. It looks at the
change you're in, **picks** one of three depths (a deterministic call the agent
owns), announces it in plain English, and runs it — writing a `SPEC.md` next to
the change. You can redirect the depth any time ("keep it light" / "go deeper");
you're never asked to ratify it up front.

**Depth sizes the interview, not the document.** Whatever the depth, you get
the same complete spec — the same sections, in the same order. Depth decides
how many questions the agent asks and how much detail each section is filled
with; it never decides which sections exist. A small change still produces a
full, reviewable spec — its sections are just shorter (a section with nothing
to say is marked `n/a — <reason>`, never silently dropped). The smallest
changes get the same structure as the largest; only the conversation is
shorter.

| Depth | The interview | Good for |
|---|---|---|
| **Lite** | Three short prompts (~30 seconds) | A typo, a one-file fix, a small mechanical change |
| **Standard** (default) | A few questions, back and forth (~3 minutes) | Most work |
| **Deep** | A full guided requirements session (the requirements specialist runs this) | A new feature, a new system, anything your users will see |

The skill **decides** the depth and announces it (e.g. *"This is a small,
contained change, so I'll just ask a few quick questions — shout if you'd
rather talk it through in more depth."*), then runs. The depth is the agent's
call, not a question put to you — a non-technical founder has no basis to
ratify "lite vs standard", and asking would be permission-theatre. Only a
*deep* spec (a ~20-min guided session) gets a one-line heads-up before it
starts, since that's real time of yours — and even then it starts, it doesn't
block.

Founder-mode is the default: plain English, no jargon. You can ask for the
raw output any time (*"show me the technical version"* / `--raw`) and get the
underlying signals and the decision as data — same substance, different shape
(Founder-Facing Conventions Rule 6).

## Required Reading (verification — MUST when running deep / standard)

A spec without a verification posture is the start of the bolted-on-at-the-end
failure mode this methodology exists to prevent ("verification can't be bolted
on at the end. It has to start as a design question — *how would we actually
verify this works?*"). Before producing a `SPEC.md` whose body is non-trivial
(standard or deep), load these three references so the spec carries a
populated `## Verification Plan` section and so the post-spec rubric pass
runs P-VER cleanly:

<!-- VERIFICATION_QUESTIONS source: plugins/sulis/references/standards/VERIFICATION_QUESTIONS.md v1.0.0 -->

- [`plugins/sulis/references/standards/VERIFICATION_QUESTIONS.md`](../../references/standards/VERIFICATION_QUESTIONS.md)
  — the canonical 20-question set (foundational Q1-Q4 +
  per-integration Q5-Q13 + per-kind Q14-Q20) and the seven-row
  kind→adapter table. **Read it; do not inline it.** The
  requirements-analyst (dispatched in Deep mode) is the agent that
  walks the founder through the applicable questions; this skill's
  job is to make sure the dispatch carries the canonical citation
  forward to the produced SRD's Verification Plan section.
- [`plugins/sulis/references/decompose-validation-rubric.md`](../../references/decompose-validation-rubric.md)
  §Phase 9 — **P-VER (Verification Plan)** — the eight-failure-mode
  rubric check this skill invokes after the spec is produced (FR-009).
  P-VER FAIL means the spec is not ready for the design pass; the
  unresolved questions return to facilitation.
- [`.architecture/verification-by-design/adrs/ADR-001-section-name-verification-plan.md`](../../../../.architecture/verification-by-design/adrs/ADR-001-section-name-verification-plan.md)
  — fixes the section heading literal to `## Verification Plan`
  (exact casing). The P-VER section-presence regex anchors on this
  literal, so the heading shape is non-negotiable.

For **lite** mode, the verification posture is captured in the short
"How we'll know it's done" line (the lite SPEC.md's third field), and
P-VER applies a lighter touch via the rubric's grandfather sub-phase —
the canonical and ADR-001 are not required reading for lite specs.
For standard and deep, this section is required reading.

## Resolving the change + the tool path (MUST — first action)

This skill runs **inside a change** (a workspace opened by
`/sulis:change start`). It reads the change's identity to know the primitive,
the intent, and where to write the spec.

1. **Resolve the script directory ONCE** (the sulis tools live in the plugin
   cache when installed downstream, or in the marketplace repo in dev):

   ```bash
   # Resolve from the ACTIVE plugin version (its bin/ is on PATH) — avoids the
   # lexical-sort cache pick that mis-ranks 0.98.0 above 0.126.0 (#49).
   SCRIPTS_DIR=""
   _sulis_bin=$(printf '%s\n' "$PATH" | tr ':' '\n' | grep -E 'sulis-ai-agents/sulis/[^/]+/bin$' | head -1)
   if [ -n "$_sulis_bin" ] && [ -d "$(dirname "$_sulis_bin")/scripts" ]; then
     SCRIPTS_DIR="$(dirname "$_sulis_bin")/scripts"
   fi
   # Dev fallback: marketplace repo cwd.
   if [ -z "$SCRIPTS_DIR" ] && [ -f "plugins/sulis/scripts/_specify_classifier.py" ]; then
     SCRIPTS_DIR="$(pwd)/plugins/sulis/scripts"
   fi
   # Last-resort fallback ONLY if PATH anchor + dev both miss: a PORTABLE
   # version-aware cache pick (numeric, NOT lexical, NOT `sort -V`).
   if [ -z "$SCRIPTS_DIR" ]; then
     SCRIPTS_DIR=$(find ~/.claude/plugins/cache -name _specify_classifier.py -type f -path '*/sulis/*/scripts/*' 2>/dev/null \
       | sed -E 's#(.*/sulis/)([^/]+)(/scripts/.*)#\2 &#' \
       | sort -t. -k1,1n -k2,2n -k3,3n \
       | tail -1 | cut -d' ' -f2- | xargs -I{} dirname {} 2>/dev/null)
   fi
   if [ -z "$SCRIPTS_DIR" ]; then
     echo "ERROR: cannot find the sulis tools. Run: claude plugin install sulis@sulis-ai-agents" >&2
     exit 1
   fi
   echo "SCRIPTS_DIR=$SCRIPTS_DIR"
   ```

   Capture the printed path and substitute the literal at each
   `$SCRIPTS_DIR` below — environment variables do NOT persist between Bash
   tool calls in Claude Code.

2. **Resolve the current change** via `resolve_current_change()` (reads the
   `SULIS_CHANGE_ID` env var → the change manifest):

   ```bash
   python3 -c "
   import sys; sys.path.insert(0, '$SCRIPTS_DIR')
   from _wpxlib import resolve_current_change
   import json
   c = resolve_current_change()
   print(json.dumps(c) if c else 'null')
   "
   ```

   - **If this prints a change** — capture `change_id`, `handle`, `slug`,
     `primitive`, `intent`, `branch`, `worktree_path`. You're inside a change;
     proceed.
   - **If this prints `null`** — there is no current change. Do NOT guess.
     Say so plainly and point the way:

     > *"I can't tell which piece of work this is for — `/sulis:specify` runs
     > inside a change. Start one with `/sulis:change start "what you're
     > doing"`, and I'll pick it up from there."*

## Step 1 — gather the three signals (deterministic)

The depth proposal comes from three signals. Gather them; never invent them.

1. **The primitive** — from the change manifest (`primitive` field). This is
   the kind of change (`fix`, `create`, `refactor`, …). One of the 22 in
   `../../references/change-primitives.md`, or a Conventional-Commits fallback
   (`feat` / `fix` / `chore`).

2. **The file count** — how many files the change touches so far.
   Best-effort: at specify time there may be no commits yet, in which case
   this is unknown (`None`). Compute it from the change branch against its
   base, run **inside the worktree**:

   ```bash
   git -C {worktree_path} diff --name-only {base_branch}...HEAD 2>/dev/null | wc -l
   ```

   If the change has no commits yet, also count staged + unstaged work:
   `git -C {worktree_path} status --porcelain | wc -l`. If both are zero, pass
   `None` (unknown) — do NOT pass `0` as if the change were empty by design.

3. **The founder-facing flag** — does the change touch a user-visible
   surface? Feed the touched paths (from the same `git diff --name-only`) to
   the classifier's `paths_touch_founder_surface()` helper. If there are no
   files yet, fall back to the primitive + intent: a `create` / `feat` /
   `generate` whose intent mentions a screen, page, flow, email, or anything
   the user sees → founder-facing.

## Step 2 — classify the depth (deterministic helper)

Call the classifier with the three signals:

```bash
python3 -c "
import sys; sys.path.insert(0, '$SCRIPTS_DIR')
from _specify_classifier import classify_depth, paths_touch_founder_surface, proposal_sentence
paths = ['src/components/Login.tsx']  # the touched paths from Step 1, or []
d = classify_depth(
    primitive='fix',          # from the manifest
    file_count=1,             # int, or None if unknown
    founder_facing=paths_touch_founder_surface(paths),
)
print(d.depth)
print(proposal_sentence(d))
"
```

The classifier is **deterministic** and **defaults to standard on
uncertainty** (unknown primitive, mid-size work, ambiguous signals). It only
proposes — it never runs a mode.

## Step 3 — decide the depth, announce it, proceed (Rule 3 + AAF; decide-and-report)

The depth is an **engineering-internal decision the agent owns** — the
classifier already computed it deterministically, and a founder has no basis
to ratify "lite vs standard". Do **not** ask them to confirm or override it;
that's the permission-theatre AAF-08 forbids (a process decision dressed as a
founder choice). Take the classified depth, announce it in one plain sentence,
and run it. The founder can always redirect *after* ("make it lighter" / "go
deeper") — the override never needs pre-asking.

> *"This is a small, contained change, so I'll write a quick three-line spec —
> shout if you'd rather a fuller one."*

- **lite / standard** → just run it (announce + proceed). No question.
- **deep** is the one case with a genuine founder-facing consequence — a full
  guided requirements session is ~20–30 min of *your* time. Still don't block:
  start it with a one-line heads-up + a cheap opt-out
  (*"This looks big enough for a full spec — that's ~20 min of questions; say
  'keep it light' if you'd rather a quick version."*), then proceed.
- The classifier defaults to standard on uncertainty; that default is the
  agent's to apply, not the founder's to confirm.

**Depth ≠ scope (MUST — see the Sulis body "Scope Posture").** The depth
(lite / standard / deep) sizes *how much specifying effort* the work
warrants — it does **not** shrink the *scope of what gets built*. Spec the
**full coherent scope** of what's asked; don't reflexively narrow it to a
"thin first slice." If the scope is genuinely too big to hold in one go,
**you** propose a phased plan (phase 1 a real, meaningful go; the deferred
phases captured to the backlog so they're not lost) — never hand the
slicing decision to the founder.

Never *interrogate* the founder to ratify the computed depth. (Genuine scope
questions discovered *while writing* the spec — what a feature should do, who
it's for — are different: those are founder-owned, ask them per AAF-01.)

## Step 4 — run the chosen mode

### Work backwards — the journey is the driver, not a trailing artifact (MUST for user-facing changes)

For any user-facing or behavioural change, the **user journey comes first** and
*drives* the requirements — it is not a verification step bolted on after the
spec is written. This is the Outside-In / Work-Backwards discipline
(`platform/methodology/METHODOLOGY.md` DT-7, DT-8): start from what the user
does and must see, then derive the requirements that make each journey step
true. A spec whose requirements were written first and whose scenarios were
reverse-engineered to match tends to prove the requirements *as written* — not
the journey the user actually walks. That gap is the green-but-broken class
(login "passed" because the only thing checked was the requirement, never the
round-trip the user lives).

Two rules, both MUST:

1. **Scenarios first.** Draft the plain-English journey (what the user does +
   what they should *see*) before — or alongside — the requirements, and let it
   shape them. In deep mode, hand the drafted journey to the requirements
   specialist as the opening frame so the SRD is derived to make the journey
   pass. The "Author the verification journey" section below is therefore the
   *entry* to a user-facing deep/standard spec, not its epilogue.
2. **Every journey is verifiable.** Every scenario carries at least one
   observable check, and its **outcome** (the final step) is observable — what
   proves it worked. `sulis-author-scenario` enforces this at authoring time
   (`assemble_scenario_graph(require_verifiable=True)`): a journey with no
   checks, or whose outcome isn't observable, is rejected. An unverifiable
   journey can report green while the feature is broken — the exact failure this
   closes.

### Lite mode

A short interview — three prompts, conversational, ~30 seconds total:

1. **What do you want this to do?** (the intent — one or two sentences)
2. **How will you know it's done?** (acceptance — what's observably true after)
3. **What should this NOT touch / what to avoid?** (the guardrail)

Those three answers fill the spec's core sections. The spec still carries the
full structure (see Output below) — the answers drive the sections that have
something to say, and any section the change doesn't touch is marked
`n/a — <reason>`, never silently dropped. Lite means a short *interview*, not a
thin document: the smallest change gets the same reviewable structure as the
largest.

**After a lite spec, design is optional.** Decomposition is usually obvious
for a small change (one Work Package). Offer the shortcut:

> *"That's small enough to go straight to a single task — want me to draft it
> and run it, or would you rather do a design pass first?"*

### Standard mode (default)

A 5–10 question facilitated conversation, **one question at a time**, ~3
minutes. Cover, in roughly this order, adapting to what the founder says:

- **Goal** — what this change is for, in the founder's words.
- **Scope** — what's in. The concrete things it will do.
- **Non-goals** — what's explicitly out (prevents scope creep later).
- **Acceptance** — how you'll both know it's done; observable behaviour.
- **Constraints** — anything it must respect (an existing convention, a data
  shape, a deadline, a thing it must not break).

Apply COACHING_STANDARD (questions over statements; hypotheses over
conclusions) and TONE_STANDARD (plain English, no banned vocabulary) through
the conversation. Then write a `SPEC.md` with sections: Intent, Scope,
Non-goals, Acceptance, Constraints.

### Deep mode — dispatch the requirements specialist (do NOT reimplement)

Deep mode is a full Software Requirements Document with use cases and
sequence / state / process diagrams in Mermaid. **The requirements specialist
owns this** — do not re-implement SRD facilitation here.

1. **Hand off in plain English** (FE-09 — name the outcome, not the
   machinery): *"This is a new piece of the product, so it's worth specifying
   properly. I'll bring in the requirements specialist — they'll walk you
   through it one question at a time and draw out the flows. Ready?"*

2. **Dispatch the agent.** Recommend the founder run the specialist directly:

   ```
   claude --agent requirements-analyst
   ```

   Pass the change's intent + the recon `CONTEXT.md`
   (`~/.sulis/changes/{change_id}/CONTEXT.md`) as the opening brief so the
   specialist starts grounded. If invoking via the Agent tool instead, use
   `subagent_type: "sulis:requirements-analyst"`.

3. **Land the output as the change's SPEC.md.** The requirements-analyst
   writes a `.specifications/{name}/` folder (SRD.md + diagrams/ + NFR.md +
   …). For a change, the founder-facing spec of record is the change's
   `SPEC.md`: write a `SPEC.md` in the change's spec area (Output below) whose
   body is — or links to — the SRD the specialist produced. Don't duplicate
   the whole SRD into SPEC.md; point to the `.specifications/{name}/` folder
   and summarise the intent + acceptance at the top so the change has one
   readable entry point.

4. **Invoke P-VER on the produced SRD (MUST for standard + deep).** Once
   the specialist returns and the SRD is on disk, run the P-VER rubric
   check from
   [`plugins/sulis/references/decompose-validation-rubric.md`](../../references/decompose-validation-rubric.md)
   §Phase 9 against the produced artifacts. P-VER asserts that the SRD's
   `## Verification Plan` section is present (per ADR-001's literal),
   the six required subsections are populated with substantive content
   (the placeholder block-list per MUC-001), every named integration
   has its `existing` / `deferred` / `out-of-scope` classification per
   the canonical's Q5-Q13 (the MUC-002 defence), and the canonical
   HTML-comment annotation resolves to a live file at a current version
   (MUC-003 + MUC-004).

   **Failure semantics (FR-009).** If P-VER fails, surface the rubric's
   founder-readable failure message in plain English (the failure mode
   name, the missing piece, the next step) and re-enter Phase 3 of the
   requirements-analyst's facilitation against the unresolved questions
   — do not stamp the specify stage as complete. P-VER PASS is the
   gate that lets `/sulis:draft-architecture` start. At lite the
   verification posture is captured lightly — from the short "How
   we'll know it's done" answer — so the full P-VER rubric pass is not
   required (the rubric's grandfather sub-phase applies); the
   `## Verification Plan` section is still present in the spec, just
   sized to what the lite interview surfaced.

## Step 5 — flag any third-party platform touch (detect + ask; do NOT run the harness)

While writing the spec, watch for a **gated third-party platform touch** —
the change integrating with a platform outside our own code (GitHub Actions,
Stripe, an email provider, a cloud API). If you spot one, note it in the spec
and tell the founder, in plain English, that a **Platform Contract** will be
needed at design time so we conform to that platform's real behaviour instead
of assuming it (per
[`PLATFORM_CONTRACT_STANDARD.md`](../../references/standards/PLATFORM_CONTRACT_STANDARD.md);
the contract itself lives at
`plugins/sulis/references/platform-contracts/{platform}.md`).

Gate it by what the change does *to* the platform (ADR-001):

- **write / deploy touch → hard-gate.** This is load-bearing: design can't
  proceed safely until the platform's contract is grounded. Surface it now so
  it's no surprise later — *"This change writes to {platform}; when we design
  it I'll ground a Platform Contract against {platform}'s own docs first."*
- **read-only touch → soft-recommend.** Note it's advisable; don't make it a
  blocker.
- **escalation:** a read-only touch that *informs a write/deploy decision* can
  be escalated to hard-gated with a one-line note (de-escalation needs a
  superseding ADR).

`specify` only **detects and asks** — it records the platform touch in the
spec so `design` inherits the signal. It does **not** run the
faithful-generation-harness; that is `draft-architecture`'s job (ADR-004).
Capture the touch in the spec's Constraints (standard) or "What to avoid"
(lite) so the design stage's platform-contract gate fires.

## Output — where SPEC.md lands

Write the change's spec next to its manifest, in the change worktree, using
the established change-storage convention:

```
{worktree_path}/.changes/{primitive}-{slug}.SPEC.md
```

This sits alongside the change manifest at
`{worktree_path}/.changes/{primitive}-{slug}.yaml` (written by
`sulis-change start`) and the recon `CONTEXT.md` lives at
`~/.sulis/changes/{change_id}/CONTEXT.md`. Keeping the spec with the manifest
means it travels with the change branch — teammates who pull the branch see
it; it's reviewable in the one PR per change (per the design's hybrid-storage
model: manifest + spec committed in the repo).

For **deep** specs, the requirements-analyst's full `.specifications/{name}/`
folder is also committed (its native home); the change's `SPEC.md` is the
short readable front door that links to it.

**Record the founder-facing flag (MUST).** Every SPEC.md opens with a tiny
frontmatter block carrying the `founder_facing` value already computed in
Step 1 (the `paths_touch_founder_surface()` result), so `design` inherits the
signal instead of re-deriving it — and so the #45 visual-contract gate knows a
user-facing surface is in scope:

```yaml
---
founder_facing: true   # or false — from the Step 1 classifier
---
```

### SPEC.md shape — one structure, always

There is **one** spec structure, emitted at every depth. Depth does not pick a
shape — it sizes the interview that fills the shape. Route the emission to the
comprehensive structure regardless of depth; depth tunes how much detail each
section carries, never which sections exist. A section the change genuinely
doesn't touch is marked `n/a — <reason>`, never silently dropped (so a thin
section is always distinguishable from a missing one):

```markdown
# Spec — {intent}

**Change:** {handle} · {primitive}

## Intent
{what this is for}

## Scope
- {in-scope item}

## Non-goals
- {explicitly out, or `n/a — <reason>` when the change has none}

## Acceptance
- {observable, testable}

## Constraints
- {must respect / must not break, or `n/a — <reason>`}
```

At **lite** the three short answers (intent / acceptance / guardrail) fill
Intent, Acceptance, and Non-goals; the remaining sections are populated from
what's known or marked `n/a — <reason>`. At **standard** the facilitated
conversation fills every section with detail. At **deep** the
requirements-analyst produces the full comprehensive document (use cases, NFR,
threat model, personas, contract) into the `.specifications/{name}/` folder,
and the change's `SPEC.md` is the short front door (Intent + Acceptance summary)
that links to it. In every case the structure is the same; only the depth of
the interview — and so the richness of the detail — changes.

After writing, report in plain English (Rule 1 — lead with the outcome):

> *"Wrote the spec for **{intent}** ({handle}). {one-line of what's in it}.
> Next up is the design pass — want me to start it?"* (for standard / deep)

or, after lite:

> *"Wrote a quick spec for **{intent}** ({handle}). It's small enough to go
> straight to a single task — want me to draft and run it, or do a design
> pass first?"*

## When to invoke this skill

- The founder has started a change and is ready to say what it should do.
- The founder says "let's spec this out" / "write down what we want" inside a
  change.
- A change's suggested next step (from recon) is `/sulis:specify`.

## When NOT to invoke this skill

- There is no current change (no `SULIS_CHANGE_ID`) — start one first with
  `/sulis:change start`.
- The founder wants the technical blueprint (components, trade-offs, ADRs) —
  that is `/sulis:draft-architecture` (design), which reads the SPEC this
  skill produces.
- The founder wants to break a finished design into a to-do list — that is
  `/sulis:plan-work`.
- The founder wants a full standalone requirements document outside a change
  (learning systems analysis, a system not yet a change) — dispatch
  `requirements-analyst` directly; this skill is the change-scoped front door.
- The founder wants to rebuild the index of existing specs — that is
  `/sulis:index-specifications`.

## Gotchas

- **The classifier decides; the agent announces; the founder can redirect.**
  It picks a depth from three signals and will sometimes pick wrong (a
  one-file change that's actually load-bearing; a `create` that's really a
  tiny stub). Announce the chosen depth and run it — do NOT wait for the
  founder to ratify it (they have no basis to judge "lite vs standard", and
  asking is permission-theatre, AAF-08). The safety net is that the founder
  can redirect *after* ("go deeper" / "keep it light") and the cost of a
  wrong default is one cheap correction, not a blocking question every time.
- **Operator vocabulary must not leak.** The signals are `primitive`,
  `file_count`, `founder_facing`; the manifest carries `change_id`, `branch`,
  `worktree_path`. None of these appear in what the founder reads. Lead with
  the readable name + handle; keep the rest for the `--raw` / technical
  version. (MUC-F1)
- **Don't pass `file_count=0` for an empty change.** At specify time a change
  often has no commits yet. Unknown is `None`, not `0` — `0` would read as
  "deliberately touches nothing" and skew the proposal toward lite. Pass
  `None` when you genuinely can't tell.
- **Deep mode is a dispatch, not a re-implementation.** The
  requirements-analyst owns SRD facilitation, diagrams, and the
  `.specifications/{name}/` folder. This skill hands off and then lands a
  short front-door SPEC.md — it does not interview the founder about use
  cases itself. Re-implementing that here would drift from the one owner.
- **Default to standard when unsure — out loud.** If the signals are
  ambiguous or the primitive is unknown, the classifier returns standard and
  says "defaulting to standard when it's not clear-cut." Surface that
  reasoning; don't present a guess as a confident call (no-hyperbole / honest
  uncertainty).
- **Lite means a short interview, not a thin document.** Don't manufacture
  detail a lite interview didn't surface — keep each section as short as the
  answers warrant, and mark a section the change genuinely doesn't touch
  `n/a — <reason>`. But never drop a section to "keep it lite": the structure
  is the same at every depth (ADR-001); only the interview — and so the
  richness of each section — is shorter.
- **`SULIS_CHANGE_ID` must resolve to a real change.** If
  `resolve_current_change()` returns `null`, stop and route to
  `/sulis:change start`. Do not write a SPEC.md into the current directory as
  a fallback — a spec with no change has no home. (MUC-F5)

## Vocabulary

- **Depth mode** — one of three Specify levels: lite / standard / deep. It
  sizes the *interview* — how many questions get asked and how much detail
  each section carries — never which sections the spec has (ADR-001).
- **Lite spec** — the same full spec structure produced from a three-prompt
  interview (intent / acceptance / what-to-avoid); untouched sections are
  marked `n/a — <reason>`. For small mechanical changes.
- **Standard spec** — the same full spec structure produced from a short
  facilitated conversation; the default.
- **Deep spec** — the same full spec structure backed by a full SRD (use
  cases + Mermaid diagrams) produced by the requirements-analyst, fronted by
  a short change SPEC.md.
- **Depth classifier** — the deterministic helper
  (`_specify_classifier.py`) that proposes a depth from file count +
  primitive + founder-facing flag; defaults to standard on uncertainty.
- **Founder-facing flag** — a signal: does the change touch a user-visible
  surface (UI, page, route, template, email)?
- **Primitive** — the change's kind (one of the 22 in
  `../../references/change-primitives.md`); a classifier signal.

## Stamp the workflow stage (on completion)

When the spec is done and you're inside a change (the `SULIS_CHANGE_ID` env
var is set), record that the change has reached the **specify** stage so
`/sulis:dashboard` reflects it. Use the `$SCRIPTS_DIR` you resolved earlier:

```bash
"$SCRIPTS_DIR/sulis-change" stage specify
```

Branch-independent, best-effort; it never blocks the stage from completing.
If `SULIS_CHANGE_ID` is unset (work outside a change), skip it. Don't narrate
this to the founder; the dashboard simply stays current (FE-09).

## Author the requirements into the brain graph (native — MUST)

The requirements are **authored natively** as brain Requirement entities during
the requirements-analyst's Phase 4 — the analyst composes each one with its real
fields (priority, verification method, acceptance criteria, and the DR-057
lenses `axis` / `level` / `significance`) sourced from a **real Opportunity**
(consumed from the change context, or minted against the product when absent).
There is **no** post-hoc regex extraction from the SRD prose: the analyst holds
the structured signal at authoring time and writes it straight to the graph.

The mechanism is the `sulis-author-requirement` CLI, which persists the
Opportunity → Requirement chain through the brain-runtime MCP into the unified
`~/.sulis/.brain` store (schema + dependency-order validated at the save
boundary, so a requirement's `source` always resolves):

```bash
"$SCRIPTS_DIR/sulis-author-requirement" \
  --spec "$SPEC_JSON" \
  --brain-root "${BRAIN_RUNTIME_ROOT:-$HOME/.sulis/.brain}"
```

The brain's downstream tools (DoD verification, cross-change requirement
coverage, the dashboard) read those entities. Best-effort: if the brain-runtime
isn't reachable the CLI returns `{"ok": false, "error": ...}` and you proceed —
the host SRD write already succeeded; authoring is a side-effect that never
blocks the stage. Don't narrate it to the founder (FE-09).

For **lite** and **standard** modes (which write a short SPEC.md, not a full SRD
with FR/NFR blocks), skip authoring — there are no structured requirements to
author. The SPEC.md is the founder-facing shorthand.

> Deprecated: the earlier `sulis-emit-requirements --from-srd` regex extractor
> (synthetic Opportunity source, default fields, boundary-bleed) is retired in
> favour of native authoring. See `dna:decision:01KXFMDNW0TMNT7YRCE9QZC476`.

## Author the verification journey (the testable-state intake — authored first for user-facing changes)

A user-facing spec *starts* from the journey, not from a list of requirements
(Work-Backwards, above). The journey is the thing the founder can run to prove
the work; the requirements are derived to make it pass. Draft the journey
**with** the founder and land each scenario as a living Scenario entity, then
let it frame the requirements conversation — in deep mode, the drafted journey
is the opening brief you hand the requirements specialist, not an artifact you
assemble after they finish.

This is founder-facing: the founder authors and reads a **plain-English
journey**. They never see Workflows, Steps, IDEF0, or `tool_ref` —
`sulis-author-scenario` assembles that graph underneath (FE-09).

1. **Draft the journey from intent + acceptance.** For each major use case /
   acceptance criterion, propose one scenario: a name + a numbered journey of
   plain-English steps (what the user does), each with what they should *see*
   ("see the payment-succeeded confirmation"). Draft from the change's intent
   and the recon `CONTEXT.md` (and, when an SRD already exists, its acceptance
   criteria) so the founder starts from something concrete, not a blank page.

   **Verifiability is a MUST (journey-rigor #5).** Every scenario carries at
   least one observable check, and its **outcome — the final step — is
   observable** (what proves the journey succeeded, e.g. "see the dashboard",
   "the response shows payment succeeded"). A step that's pure navigation
   ("open the app") needn't assert, but the journey as a whole and its outcome
   must. `sulis-author-scenario` rejects an unverifiable journey at authoring
   time; an unobservable journey can report green while the feature is broken.

2. **Refine with the founder, one at a time.** Read each journey back in plain
   English; let them add / cut / reword steps. COACHING tone (questions over
   statements). Never expose mechanism vocabulary.

3. **Assemble + emit** each agreed scenario via a journey-spec JSON:

   ```bash
   "$SCRIPTS_DIR/sulis-author-scenario" \
     --journey /tmp/journey-N.json \
     --out "{worktree_path}/.changes/{primitive}-{slug}.scenarios.jsonld" \
     --emit --repo-root "$(git rev-parse --show-toplevel)"
   ```

   The journey-spec fields:
   - `name` — the scenario name.
   - `verifies` — the Requirement ids for the FRs this scenario proves. These
     are deterministic: `dna:requirement:<ULID>` where the ULID derives from
     `requirement:{srd_path}:{FR-id}` (the same derivation the requirements emit
     used in the step above — reuse those exact ids).
   - `exercises` — a **synthetic Design placeholder** (deterministic from the
     change, e.g. seed `design-placeholder:{slug}`). There's no Design entity at
     specify time; this resolves when the design stage emits the real Design —
     the same synthetic-placeholder convention as the Requirement→Opportunity
     ref. Record the placeholder nature in the change notes.
   - `tenant` — the project's tenant ref.
   - `seed` — a stable string (e.g. `"{slug}:{scenario-name}"`) so re-authoring
     is idempotent.
   - `steps` — `[{ "instruction": "...", "asserts": ["..."] }, ...]` from the
     founder-edited journey.

   `--emit` persists the Scenario + its Workflow + Steps as long-living brain
   entities; `--out` writes the durable authored bundle that travels with the
   change branch (so the scenarios evolve with the change, not lost in it).

Best-effort + no mechanism narration (FE-09): the founder hears *"I've written
N verification scenarios you'll be able to run to check this works"* — never the
entities. Skip for lite/standard modes (no Requirement entities to verify
against).

## See also

- `../../scripts/_specify_classifier.py` — the depth classifier
  (`classify_depth`, `paths_touch_founder_surface`, `proposal_sentence`).
- `../../scripts/sulis-author-scenario` — assembles a plain-English journey
  into a Scenario + Workflow + Steps graph and emits it (the testable-state
  intake); `../../scripts/_scenario_authoring.py` is its assembler.
- `../../docs/scenario-authoring-source-design.md` — the design this realises.
- `../../scripts/sulis-change` — `stage` stamps the workflow position read by
  `/sulis:dashboard`.
- `../../scripts/_wpxlib.py` — `resolve_current_change()` (SULIS_CHANGE_ID →
  manifest).
- `../change/SKILL.md` — `/sulis:change start` opens the workspace this skill
  runs inside.
- `../draft-architecture/SKILL.md` — the design stage that reads this SPEC.
- `../index-specifications/SKILL.md` — indexes deep specs'
  `.specifications/{name}/` folders.
- `../../agents/requirements-analyst.md` — the specialist deep mode dispatches.
- `../../references/founder-facing-conventions.md` — Rules 1-6.
- `../../references/change-primitives.md` — the 22-primitive vocabulary.
- `../../docs/change-as-primitive-design.md` — the design this skill realises
  (Phase 6b; § "Depth modes for Specify").
