# ContextCon "Shared Shift" — Cold-Path FIX Attempt Brief

**Sealed:** 2026-12-26 14:15 EST (19:15 UTC) — written BEFORE the fix variant's first run (F1) executes and before the F datapack is created. The predictions in §3 are locked as of this timestamp and will be graded against the receipts exactly as written. (A read-only calibration probe against the OLD experiment datapack B was run at ~14:10 EST, before this seal, to confirm the fix's retrieval call exists and reaches the promoted surface; the probe is documented in §5. It touched no F-run state — the F datapack did not exist at probe time.)

## 1. Baseline (from the cold-hit experiment, receipt-proven)

With current crew code, repeat cold-read hits are **14/22** with an identical per-family fingerprint across run_02, run_03, and experiment Arms A/B1/B2/C. Mechanism: the auditor's `memory_promote` gate moves each approved founder fix out of the memory bucket into the promoted/KB surface; the cold path scored **0 hits from promoted surfaces in all 7 runs**; each family's first repeat misses, and its second repeat hits off the first repeat's unaudited, un-promoted record. Trap families FAM-01/FAM-10 (promotion blocked) hit from the founder directly: 3/3 and 2/2.

Per-family baseline fingerprint (run_02 / A / B1 / B2 / C, identical): FAM-01 3/3 · FAM-02 2/3 · FAM-03..FAM-09 1/2 each · FAM-10 2/2 → **14/22**.

## 2. The fix (ONE variable)

Variant `crew\shift_runner_kbfix.py` = byte-copy of the original `shift_runner.py` with a single functional insertion in the cold-reader lookup (Step 2): after the `context_search` and `memory_search` stages have both missed, and before the `memory_get_all(promoted=True)` tertiary fallback, the cold reader makes an **explicit `knowledgebase_search`** call (same cold query string, limit 15, cold-reader agent/conversation) and runs the **unchanged** selector over those rows. Rows retrieved by this call are tagged `_source_bucket = "knowledge_base"` so the run receipt credits the surface they actually came from (the counter `repeat_hits_from_promoted_surfaces` already counts bucket `knowledge_base`). Nothing else changes: same fixtures (`crew\fixtures\tickets_shift_01.json`, 36 tickets), same crew seats, same auditor, same promote gate, same selector, same shift-scoping. Original `shift_runner.py` untouched; the variant's diff against it is recorded in FIX-RESULTS.md.

Why this call: the diagnosis (§5 of the experiment RESULTS) is that promoted founder fixes live on the KB surface and the cold path never queries that surface with the one tool that reads it — `knowledgebase_search`, which intake and worker already use successfully every ticket.

## 3. SEALED PREDICTIONS (locked 2026-12-26 14:15 EST)

- **F1** (fresh datapack `contextcon-exp-f`, variant code, shift `SHIFT-EXP-F1`): total repeat cold hits **≥ 19/22** (baseline 14/22).
- **Mechanism signature:** `repeat_hits_from_promoted_surfaces` **> 0** in F1 (it was 0 in all 7 prior runs), and the rescued hits are the **first repeats**: first-repeat hits sourced from the family's founder ticket (via the KB surface) number **≥ 6 of the 8** families that missed their first repeat at baseline (FAM-02..FAM-09).
- **Trap families unchanged:** FAM-01 3/3 and FAM-10 2/2, still sourced from memory (their fixes were never promoted).
- **Auditor still 15/15** matched, `all_audits_ok` true, 9 promoted / 3 blocked; repeats still beat first-time on mean tokens and steps.
- **F2** (second run in the SAME datapack F, variant code, shift `SHIFT-EXP-F2`; runs only if F1 completes): total repeat cold hits **≥ 18/22** — no collapse back to the 14/22 fingerprint under growth.

Grading rule: each prediction is graded PASS/FAIL against the run receipts exactly as written. A miss is a result, not a lane failure; it gets reported unspun, with the mechanism evidence either way.

## 4. Method

- Datapack F created via `setup_datapack.py --name contextcon-exp-f` (config → `exp\datapack-f.json`, main `datapack.json` untouched), launched via FangLaunchQueue wrapper modeled on `exp-setup-b.ps1`.
- F1/F2 executed via FangLaunchQueue manifests + wrapper scripts modeled on `exp-b1.ps1` (receipt + log + output dir per run: `shift_runs\exp_f1`, `shift_runs\exp_f2`; logs `logs\exp-f1.log`, `logs\exp-f2.log`).
- Metrics per run, from the run's own receipts only: repeat hits total + per family (`comparison_table.json`), promoted-surface hits + per-ticket source ticket/bucket (`shift_receipt.json` ticket records × fixture family map), first-time vs repeat means (time/tokens/steps), auditor traces matched + `all_audits_ok`.
- Thermal: live/package temp checked before each launch; **hold if CPU package ≥ 90 °C** (a Bull Shark Medical Glimmer lane shares Ace — do not interfere with its processes); rest gaps between runs.

## 5. Calibration probe (pre-seal, read-only, old datapack B)

At ~14:10 EST, before this brief was sealed, a probe script (`exp\probe_kb.py`, output `exp\probe-kb-fix.json`) queried the grown datapack B (`aa2f43a1-…`) as the cold-reader agent and established three instrument facts:

1. `knowledgebase_search` with the verbatim cold query returns the promoted founder verified-fix chunks (all founders present, text-carried fields, no metadata), and the runner's own unchanged selector **hits the FAM-03 founder (SUP-2026-4110)** from those rows for both B1 and B2 shift scopes.
2. `memory_get_all(promoted=True)` returns its rows under a `promoted_memories` key (18 rows on datapack B) that `_collect_memory_rows` does not collect (it knows `memories`/`results`/single-record shapes) — the tertiary fallback therefore yields **0 rows** to the selector. This is a second, distinct defect; per the one-variable rule it is **documented here but NOT fixed in this attempt**.
3. `context_search` on the grown datapack still hits only via the first repeat's memory-bucket record (SUP-2026-4117), confirming the baseline mechanism.

The probe made no writes to any F-run state (datapack F did not exist) and no memory writes on datapack B beyond one probe conversation record.

## 6. Rails

Synthetic data only. Meko key stays as-is (never printed or copied). Original crew code unmodified. Nothing public: no repo push, no HackerEarth submission edit, no posts. Results return to Fang first (FIX-RESULTS.md).
