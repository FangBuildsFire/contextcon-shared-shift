# ContextCon "Shared Shift" — Cold-Hit Experiment Brief

**Sealed:** 2026-12-26 13:03 EST (18:03 UTC) — written BEFORE any experiment datapack was created and BEFORE any experiment run executed. The predictions in §3 are locked as of this timestamp and will be graded against the receipts exactly as written.

## 1. Background

The Shared Shift crew (intake / worker / cold reader / auditor) runs a 36-ticket synthetic shift (14 first-time / 22 repeats in 10 families) against a Meko datapack. In the shared datapack `contextcon-shared-shift-2026` (id `2477efac-25e7-40d8-b8be-03c425a2feec`), the repeat cold-read hit rate declined across successive shifts:

| Run | Shift ID | Cold hits | Notes |
|---|---|---|---|
| run_01 | SHIFT-2026-1226-FULL-01 | 22/22 (100%) | datapack near-fresh |
| run_02 | SHIFT-2026-1226-FULL-02 | 14/22 (63.6%) | datapack grown by run_01 |
| run_03 | SHIFT-2026-1226-FULL-03 | 12/22 (54.5%) | FAM-02 0/3; most 2-repeat families exactly 1/2 |

All other metrics stayed healthy in every run (auditor 15/15 matched, repeats faster/cheaper than first-time). Misses fall back safely to the worker — this is a retrieval-quality question, not a correctness failure.

**Mechanism under test (from code read, Dec 26):** for each repeat ticket, the runner's cold reader tries, in order: (1) `context_search` (limit 15) with query `SHIFT-VERIFIED-FIX {category} {item_sku} {item} {symptom}`; (2) `memory_search` (limit 15) with a similar unscoped query; (3) `memory_get_all(promoted=True, page 1, size 100)`. The selector (`_select_verified_fix_for_cold_reader`) then filters retrieved rows to the CURRENT shift_id. Retrieval is therefore semantic and datapack-wide, while acceptance is shift-scoped: if prior shifts' similar verified-fix rows crowd the current shift's row out of the top-15 window, the lookup misses even though the row exists. Separately, within a run, a family's first repeat can fire before the founder fix has been auditor-promoted / vector-indexed (indexing lag), while later repeats hit.

## 2. Hypotheses

- **H1 — Memory growth:** accumulated rows from prior shifts crowd the current shift's verified fixes out of the semantic top-15. Predicts a fresh datapack restores the hit rate.
- **H2 — Within-run indexing lag:** misses are driven by promotion/indexing timing inside the run, independent of datapack history. Predicts a fresh datapack does NOT restore the hit rate, but a settle/retry on miss does.
- **H3 — Both:** growth and lag each contribute.

## 3. SEALED PREDICTIONS (locked 2026-12-26 13:03 EST)

- **Arm A** (fresh datapack, unmodified code): **≥ 18/22** cold hits if H1 (growth) is the main cause.
- **Arm B1** (fresh datapack, shift-scoped query variant): **≥ 18/22**.
- **Arm B2** (scoped variant, SAME datapack as B1 after B1's writes — grown): **≥ 16/22** if scoping defeats growth.
- **Arm C** (conditional — only if Arm A lands ≤ 14/22, i.e. H1 wrong): unmodified code + settle/retry on miss, fresh datapack: **≥ 18/22** if H2 is the main cause.
- Decision rule: A ≥ 18/22 → H1 supported. A ≤ 14/22 → H1 rejected as main cause; run Arm C to test H2. B2 ≥ 16/22 with B1 ≥ 18/22 → scoping defeats growth (H1 mechanism confirmed AND remediated). Intermediate A (15–17/22) → H3 territory; grade as partial and say so.

## 4. Arms & method

All runs: same fixtures (`crew\fixtures\tickets_shift_01.json`), same playbook, full 36-ticket shifts, distinct shift IDs, executed via FangLaunchQueue with wrapper scripts modeled on `run-shift-run03.ps1`. Thermal check (health.jsonl, CPU package < 90 °C) before each run; rest gaps between runs.

- **Arm A:** new datapack `contextcon-exp-a` (via `setup_datapack.py --name`, config/receipt written to `exp\`, main `datapack.json` untouched). Unmodified `shift_runner.py`, `--datapack-id <A>`, shift `SHIFT-EXP-A1`, out `shift_runs\exp_a1`.
- **Arm B:** new datapack `contextcon-exp-b`. Variant `crew\shift_runner_scoped.py` = byte-copy of `shift_runner.py` with ONLY the two cold-lookup query strings changed to include the shift scope token: `SHIFT-VERIFIED-FIX shift_id={shift_id} {category} {item_sku} ...` (the verified-fix memory text literally contains `shift_id=<id>`, written by the worker at line ~2393 of the runner). Original file untouched; diff recorded in RESULTS.md.
  - **B1:** scoped, fresh datapack B, shift `SHIFT-EXP-B1`, out `shift_runs\exp_b1`.
  - **B2:** scoped, SAME datapack B (now grown by B1's full shift), new shift `SHIFT-EXP-B2`, out `shift_runs\exp_b2`. This replicates the run_02/run_03 growth condition with scoping on.
- **Arm C (conditional):** new datapack `contextcon-exp-c`. Variant `crew\shift_runner_retry.py` = copy of the ORIGINAL runner with one change: if context_search + memory_search both miss, wait a bounded settle (20 s) and re-run both searches once before the promoted-memories fallback. Shift `SHIFT-EXP-C1`, out `shift_runs\exp_c1`.

## 5. Metrics per run (from the run's own receipts)

- Repeat cold hits total (/22) and per family (from `comparison_table.json` `by_family`), FAM-02 called out.
- First-time vs repeat means: resolution time, total tokens, steps (from `comparison_table.json`).
- Auditor: traces matched / total, `all_audits_ok` (from `shift_receipt.json` + `auditor_traces_summary.md`).
- Run exit status + receipt/log paths on Ace for every number.

## 6. Rails

Synthetic data only. Meko key stays as-is (never printed or copied). Nothing public: no repo push, no HackerEarth submission edit, no posts. Results return to Fang first (RESULTS.md).
