# The Cold-Hit Decline: A Sealed Experiment, a Receipt-Proven Cause, and a Sealed Fix

*This document is the post-rehearsal chapter of Shared Shift. The three rehearsal runs (`run_01`–`run_03`) left one open quality finding: repeat cold-read hits declined 22/22 → 14/22 → 12/22 as the shared datapack accumulated memory. Rather than ship the plausible explanation ("indexing and retrieval lag"), we sealed an experiment against it, let the receipts arbitrate, and then sealed a fix against the diagnosed cause. Both briefs were written and timestamped **before** any of their runs executed; both results files grade the runs against those locked predictions, including the predictions that failed. Full primary sources: [`docs/experiment/BRIEF.md`](experiment/BRIEF.md), [`docs/experiment/RESULTS.md`](experiment/RESULTS.md), [`docs/experiment/FIX-BRIEF.md`](experiment/FIX-BRIEF.md), [`docs/experiment/FIX-RESULTS.md`](experiment/FIX-RESULTS.md). The fix runner ships in this repo as [`crew/shift_runner_kbfix.py`](../crew/shift_runner_kbfix.py).*

---

## 1. What we observed — and what we got wrong first

Across the three rehearsal runs on the shared datapack, repeat cold-read hits fell:

| Run | Cold hits | Notes at the time |
| --- | --- | --- |
| `run_01` | **22/22 (100%)** | datapack near-fresh |
| `run_02` | **14/22 (63.6%)** | datapack grown by `run_01` |
| `run_03` | **12/22 (54.5%)** | `FAM-02` 0/3 |

Everything else stayed healthy in every run (auditor 15/15 matched once wired; repeats faster and cheaper than first-time tickets; every miss fell back safely to the Worker — no ticket ever closed on an unverified claim). Our first written explanation, in the original README and deck, was **indexing and retrieval lag** as memory accumulated. That explanation was plausible. It was also wrong, and the experiment below is how we found out.

## 2. The sealed experiment (predictions locked 2026-12-26 13:03 EST)

Three hypotheses were put on the record before any run:

- **H1 — Memory growth:** rows from prior shifts crowd the current shift's verified fixes out of the semantic top-15 window. Predicts a fresh datapack restores the hit rate.
- **H2 — Within-run indexing lag:** misses are driven by promotion/indexing timing inside the run. Predicts a fresh datapack does *not* restore the rate, but a settle/retry on miss does.
- **H3 — Both.**

Four arms ran the identical 36-ticket battery (same fixtures, same crew, same auditor):

| Arm | Setup | Sealed prediction | Result |
| --- | --- | --- | --- |
| **A** | Fresh datapack, unmodified code | ≥ 18/22 if H1 | **14/22 — FAILED** |
| **B1** | Fresh datapack, shift-scoped query variant | ≥ 18/22 | **14/22 — FAILED** |
| **B2** | Scoped variant, same datapack grown by B1 | ≥ 16/22 if scoping defeats growth | **14/22 — FAILED** |
| **C** | Fresh datapack, 20 s settle + re-query on miss | ≥ 18/22 if H2 | **14/22 — FAILED** |

Every arm landed on **exactly 14/22 with the identical per-family fingerprint** as `run_02` (FAM-01 3/3 · FAM-02 2/3 · FAM-03..FAM-09 1/2 each · FAM-10 2/2). That stability is itself the finding: the hit rate is pinned by a deterministic within-run mechanism — not by datapack history, query phrasing, or short indexing delays.

**Verdicts: H1 rejected as the main cause. H2 rejected in its operationalized form. H3 not supported.**

Two side findings, stated plainly:

- **`FAM-02`'s 0/3 in `run_03` was variance**, not a family defect: it scored 2/3 in all four experiment arms, with the same shape as every other family.
- **The original three-run trend was confounded.** `run_01`'s 22/22 ran the *pre-wiring* runner — its receipt has no `learning_gate_summary` and no `knowledge_base_usage` at all. There was no promote gate, so no fix was ever moved and every repeat found the founder's record in memory. The "decline" coincides exactly with the promote-gate wiring landing, *not* with datapack growth. The experiment separates what the rehearsal trend could not.

## 3. The actual mechanism (receipt-proven)

Per-ticket records in each run's `shift_receipt.json` expose the exact chain, identical in every post-wiring run:

1. A family's founder ticket is solved by the Worker, which writes a `verified_fix` record to the **memory bucket**. The Final-Pass Auditor approves it (VERIFIED_MATCH) and the learning gate calls `memory_promote` — the record is **moved out of the memory bucket** into the promoted / Knowledge Base surface.
2. The family's **first repeat then misses**: the founder's fix is no longer in the memory bucket, and the cold path retrieved **zero hits from promoted surfaces in all 7 runs examined** — every actual hit came from `bucket=memory`.
3. The missed repeat falls back to the Worker, which writes a **new** `verified_fix` for the repeat ticket. Repeat tickets are not in the audited set, so this record is **never promoted** and stays in the memory bucket.
4. The family's **second repeat hits** — sourced from the **first repeat's ticket**, not the founder's, in every case.

The two exceptions prove the rule: **FAM-01 and FAM-10 are trap families** — their founder claims were REJECTED by the auditor, so their canonical fixes were never promoted out of the memory bucket, and their repeats hit **directly from the founder record** (3/3 and 2/2 in every run).

In short: **the promote gate was working exactly as designed — and the cold reader was never re-pointed at the surface the gate promotes *to*.** Query scoping (Arm B) cannot help: you cannot scope your way to a record that is no longer in the searched bucket. A settle/retry (Arm C) cannot help for the same reason: the record is not "not yet indexed" in the memory bucket; it is gone from that bucket.

## 4. The sealed fix (predictions locked 2026-12-26 14:15 EST)

One variable changed. In the variant runner (`crew/shift_runner_kbfix.py`), after the `context_search` and `memory_search` stages both miss and before the tertiary promoted-memories fallback, the cold reader makes one **explicit `knowledgebase_search`** call (verbatim cold query, limit 15) and runs the **unchanged** selector over its rows, tagged `bucket=knowledge_base`. Nothing else differs: same fixtures, same crew seats, same auditor, same promote gate, same selector. The original `crew/shift_runner.py` is untouched.

Sealed predictions and graded results:

| Prediction | Result |
| --- | --- |
| **F1** (fresh datapack, fix variant): repeat cold hits **≥ 19/22** (baseline 14/22) | **22/22 (100%) — PASS** |
| Mechanism signature: promoted-surface hits **> 0** in F1 (0 in all 7 prior runs) | **17 — PASS** |
| First-repeat hits sourced from the founder ticket: **≥ 6 of the 8** baseline-missing families | **10 of 10 first repeats** sourced from the founder — **PASS, exceeded** |
| Trap families unchanged: FAM-01 3/3, FAM-10 2/2, sourced from memory | **PASS** (the 5 memory hits + 17 KB hits account for all 22) |
| Auditor still **15/15**, 9 promoted / 3 blocked; repeats beat first-time on tokens and steps | **PASS** (15/15 in both fix runs) |
| **F2** (same datapack, grown by F1): **≥ 18/22** — no collapse under growth | **22/22 (100%) — PASS** |

Per-family, both fix runs are at full marks — FAM-02 3/3; FAM-03..FAM-09 2/2; traps 3/3 and 2/2. The 14/22 fingerprint is gone, fresh and grown alike.

Efficiency with the fix (runner-produced means, first-time → repeat):

| Run | Time | Tokens | Steps |
| --- | --- | --- | --- |
| **F1** | 8,268.94 → 5,976.22 ms (**+27.73%**) | 1,050.93 → 484.18 (**+53.93%**) | 7 → 3 (**+57.14%**) |
| **F2** | 9,413.65 → 6,604.77 ms (**+29.84%**) | 1,054.93 → 484.18 (**+54.10%**) | 7 → 3 (**+57.14%**) |

A bonus structural effect: because a hitting first repeat writes no new `verified_fix`, the baseline's shadow-copy dynamic disappears entirely — in F1/F2 **every** non-trap repeat, first and second alike, resolves from the **single audited, promoted founder record** via the Knowledge Base. That is the behavior the Shared Shift design claimed all along; the fix is what makes the cold path actually do it.

## 5. The documented-but-unfixed footnote

The calibration probe run before the fix also found *why* the cold path's tertiary fallback never rescued a miss: `memory_get_all(promoted=True)` returns its rows under a `promoted_memories` key that the runner's row collector does not collect (it knows the `memories`/`results`/single-record shapes), so the fallback yields **0 rows** to the selector. Per the one-variable rule, this second defect was **documented, not fixed**, in the fix attempt. It is now moot for the cold path (the Knowledge Base stage fires before the fallback and hits), but any other consumer of that fallback inherits the dead letter. It is recorded here, and in `docs/experiment/FIX-BRIEF.md` §5, for a separate sealed repair.

## 6. Scope of the claim

22/22 is a statement about this 36-ticket synthetic battery, this crew, and this datapack service — not a universal retrieval guarantee. What generalizes is the mechanism and its fix pattern: **if a promote gate moves records across surfaces, every read path must be re-pointed at the destination surface explicitly — a fallback that "also checks promoted" is not evidence it can see them.** That is also why the experiment mattered more than the fix: the plausible story (growth, lag) was wrong in a way only receipts could show, and the sealed predictions are what forced us to believe them.
