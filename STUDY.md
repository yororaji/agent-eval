# Feature-only review study

This offline experiment asks whether a classifier can help a human reviewer
when the original reports are unavailable. It produces no filtering, approval,
resolution or write actions. There is no live command. No spend is authorized.

## Reproduce the rehearsal

Use the repository's installed tools and locked dependencies.

```sh
study() {
  mise exec -- uv run --locked --offline python -I -m agent_eval.study "$@" tests/study.ndjson
}
study dry-run
study mock
```

The original `agent_eval` dry-run on `tests/synthetic.jsonl` estimates six
requests and 6,870 input tokens. Its constant mock predicts in, duplicate
and fixed, incorrectly excluding an active failure on the last axis.
The synthetic URL cannot supply a public snapshot for live verification.
The original route also uses raw finding, task, prior and change text.
Do not use that route for this study.

## Freeze the experiment

Each numbered line in `tests/study.ndjson` is one synthetic case. Lines 1–12
are for development. Freeze the rubric, thresholds, fixture hash, model and
baseline before scoring lines 13–72. The public holdout tests a fixed protocol,
with no claim of blinding or population representativeness. Do not tune on it.
A changed protocol needs fresh holdout cases.

The module owns the closed feature vocabulary and six fixed Noul questions.
The request builder only serializes the seven features into state. Labels,
line numbers and split membership stay local. Never add text, source, links,
logs, account details or real review data. No language field is needed.
Identical request bytes share one score within a split. Overlap across splits
fails validation.

### Adjudication before model access

The expected labels are synthetic stipulations for human review. Have a
reviewer check each axis independently before seeing scores. Record any
disagreement locally and freeze corrections before evaluation. Do not infer a
fix from agreement, merge or thread status.

- **Scope** asks whether the task covers the reported behavior. Explicit and
  excluded requirements give in and out. Missing or conflicting evidence gives
  unknown. A related requirement may be essential (in) or adjacent (out).
- **Duplicate** compares cause and site of the strongest prior report.
  Matching both supports yes even with incomplete history. No requires complete
  history and either no prior report or a definite mismatch. Otherwise abstain.
- **Fixed after change** requires an original reproduction. A continuing failure
  gives no. A passing reproduction on the changed path gives yes. Absent or
  conflicting tests leave the answer unknown. Partial results can reflect a
  surviving original failure or a different remaining failure.

The conservative baseline abstains on related requirements and partial results.
Cases 13 and 14 share identical features but differ on whether the requirement
is essential. Cases 15 and 16 differ on which failure remains. No deterministic
feature-only classifier can distinguish the members of either pair. Retain both
labels and show the cost of guessing.

### Read the report

For each axis require sufficiency of at least 0.8. A yes score of at least
0.8 is positive, at most 0.2 is negative, and the middle is unknown.
Missing or conflicting requirements and missing or conflicting reproduction
evidence force abstention. With no prior report, complete history yields no,
otherwise unknown. An incomplete history cannot establish a negative.

Confusion counts include unknowns. Agreement and per-label precision/recall
exclude unknown truth. Abstaining on known truth counts against recall.
Undefined rates are null. Coverage is the fraction of all cases answered.
Dangerous errors are false out, duplicate or fixed decisions. Inspect unknown
truth predictions separately. The active subset is in, nonduplicate and
unfixed. Count an active case only once even if two axes would exclude it.

The mock gives every question 0.9 and reports estimated input as simulated
usage. On the holdout it would exclude all eight active cases. The baseline
excludes zero. Model accuracy remains unknown. The last two columns count mock
abstentions and dangerous errors among all 60 cases.

| Axis               | Known | Base hits | Mock hits | Abstain | Danger |
| ------------------ | ----: | --------: | --------: | ------: | -----: |
| Scope              |    45 |        25 |        28 |      15 |      0 |
| Duplicate          |    45 |        45 |        21 |       5 |     24 |
| Fixed after change |    41 |        28 |        17 |      19 |     24 |

## Decision before any future execution

Current fixture SHA-256
`010ac22e0fd0405ef5e5e705e7d211ec84b2f27bf4dc610ee516a83b33b1f93b`.

For planning only, assume jev-1.16.0, $0.042 per million input tokens,
no output charge and 65,536 input tokens per request as a conservative bound.
The dry-run counts 70 distinct bodies, 92,859 bytes total and 1,336 bytes
maximum (limit 2,048). Twice the UTF-8 bytes plus 512 per body gives 221,558
estimated input tokens or $0.009305436. At full context the 70 requests would
cost $0.19267584. Even 72 attempts at that bound give $0.198180864.

**Proposed decision** — approve at most $0.20 and 72 attempts for this stage
only, or decline and keep the offline baseline. Until explicit approval,
stop here. Before any run, recheck the price, billing units, context limit,
model and six-answer schema, balance, auto-recharge, provider spend controls,
terms and retention. Stop if the assumptions or approved limits no longer hold.

A separate reviewed integration must bind approval to the audited fixture and
request bytes and use the existing no-repeat ledger before each attempt.
Follow PR #6's automatic selection of the standard settings file at
`$HOME/.config/yororaji/infra-config-private/agent-eval/config.toml`.
If present, it takes precedence. Require explicit `--resolve-key-ref` consent
and complete the approval checks before resolving the reference. Invalid or
unreadable settings must stop the run. Only an absent file permits the legacy
key path.

No special context headers, retries or second credential path.
The injected test sender stops on a failure,
bad response or excess usage. Local estimates cannot prevent a single request
from overrunning a tighter cap. Reconcile actual usage before proceeding.

Compare against human judgments and the baseline on the frozen holdout.
Stop on any dangerous exclusion or absent improvement in useful coverage
without loss of agreement. Only if results warrant it, propose a separate
24-case synthetic routing study for ambiguous requests. That needs its own
approval. Keep authorization and credential decisions deterministic.
