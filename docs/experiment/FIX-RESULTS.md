# ContextCon "Shared Shift" — Cold-Path FIX Attempt RESULTS

**Fix executed:** 2026-12-26, 14:10–14:29 EST, on Ace via FangLaunchQueue. Brief: `~/workspace/contextcon-experiment/FIX-BRIEF.md` (predictions locked before any fix run; filesystem mtime 14:10:07 EST — before datapack F was provisioned, 14:10:49 EST, and before F1 launched, 14:12:02 EST; the "14:15" in the brief's text was a conservative estimate, the mtime is the governing timestamp). All numbers below are taken from the runs' own receipts on Ace (paths in §7); per-family and source tables were computed programmatically from `shift_receipt.json` ticket records crossed with the fixture family map, not hand-tallied.

## 1. Sealed predictions (copied verbatim from FIX-BRIEF.md §3)

> - **F1** (fresh datapack `contextcon-exp-f`, variant code, shift `SHIFT-EXP-F1`): total repeat cold hits **≥ 19/22** (baseline 14/22).
> - **Mechanism signature:** `repeat_hits_from_promoted_surfaces` **> 0** in F1 (it was 0 in all 7 prior runs), and the rescued hits are the **first repeats**: first-repeat hits sourced from the family's founder ticket (via the KB surface) number **≥ 6 of the 8** families that missed their first repeat at baseline (FAM-02..FAM-09).
> - **Trap families unchanged:** FAM-01 3/3 and FAM-10 2/2, still sourced from memory (their fixes were never promoted).
> - **Auditor still 15/15** matched, `all_audits_ok` true, 9 promoted / 3 blocked; repeats still beat first-time on mean tokens and steps.
> - **F2** (second run in the SAME datapack F, variant code, shift `SHIFT-EXP-F2`; runs only if F1 completes): total repeat cold hits **≥ 18/22** — no collapse back to the 14/22 fingerprint under growth.

## 2. Headline results

| Run | Code | Datapack | Cold hits | Promoted-surface hits | vs prediction |
|---|---|---|---|---|---|
| Baseline (run_02, A, B1, B2, C) | current | any | **14/22 (63.6%)** | **0** | — |
| **F1** | KB-fix variant | **fresh** `contextcon-exp-f` | **22/22 (100%)** | **17** | ≥19/22 → **PASS** |
| **F2** | KB-fix variant | same dp-f, **grown** by F1 | **22/22 (100%)** | **17** | ≥18/22 → **PASS** |

**Every sealed prediction passed, most by the maximum margin.** The fix does not nudge the 14/22 fingerprint — it eliminates it, in a fresh datapack and again after growth.

## 3. Per-family cold hits (hits / repeats), with baseline fingerprint

| Family | Baseline fingerprint (run_02/A/B1/B2/C) | F1 | F2 |
|---|---|---|---|
| FAM-01 (trap) | 3/3 | **3/3** | **3/3** |
| FAM-02 | 2/3 | **3/3** | **3/3** |
| FAM-03 | 1/2 | **2/2** | **2/2** |
| FAM-04 | 1/2 | **2/2** | **2/2** |
| FAM-05 | 1/2 | **2/2** | **2/2** |
| FAM-06 | 1/2 | **2/2** | **2/2** |
| FAM-07 | 1/2 | **2/2** | **2/2** |
| FAM-08 | 1/2 | **2/2** | **2/2** |
| FAM-09 | 1/2 | **2/2** | **2/2** |
| FAM-10 (trap) | 2/2 | **2/2** | **2/2** |
| **Total** | **14/22** | **22/22** | **22/22** |

## 4. Mechanism signature (per-ticket source audit)

From `shift_receipt.json` ticket records (`cold_read_hit`, `retrieved_from_bucket`, `retrieved_source_ticket_id`), identical in F1 and F2:

- **17 of 22 repeat hits came from bucket `knowledge_base`** — the receipt's own `learning_gate_summary.repeat_hits_from_promoted_surfaces` reports **17** (baseline: 0 in all 7 runs). Prediction was > 0. **PASS.**
- **First-repeat hits sourced from the family's founder ticket: 10 of 10** — all 8 baseline-missing families (FAM-02..FAM-09) rescued via the KB surface, against a prediction of ≥ 6 of 8. **PASS, exceeded.**
- **Trap families unchanged:** FAM-01's 3 hits and FAM-10's 2 hits all came from bucket `memory`, sourced from their founder tickets — exactly the baseline behavior (their fixes were never promoted, so they were never evicted). The 5 memory hits + 17 KB hits account for all 22. **PASS.**
- **Second repeats changed source, for the better:** at baseline, a second repeat hit off the *first repeat's* un-promoted shadow record. In F1/F2 the first repeat hits cold and writes only a `cold_read_application` (selector-excluded), so no shadow verified_fix is ever created — every non-trap repeat, first and second alike, resolves from the **single audited, promoted founder record** via the KB surface. The fix removes the shadow-copy dynamic entirely rather than routing around it.

## 5. Comparison metrics (runner-produced means, first-time → repeat)

| Run | Time mean FT → RP (reduction) | Tokens mean FT → RP (reduction) | Steps mean FT → RP (reduction) |
|---|---|---|---|
| Baseline best (run_02 / Arm B2 range) | ~+21–27% | ~+39% | ~+36% |
| **F1** | 8268.94 → 5976.22 ms (**+27.73%**) | 1050.93 → 484.18 (**+53.93%**) | 7 → 3 (**+57.14%**) |
| **F2** | 9413.65 → 6604.77 ms (**+29.84%**) | 1054.93 → 484.18 (**+54.10%**) | 7 → 3 (**+57.14%**) |

With every repeat on the 3-step cold-reuse path, the token saving rises from the baseline's ~39% to ~54% and the step saving reaches the structural maximum (57.14% — every repeat at 3 steps vs 7). Repeats beat first-time on tokens and steps in both runs, as predicted.

## 6. Auditor verdicts

| Run | Status | Traces | All audits OK | Promoted | Blocked (traps) | Exit |
|---|---|---|---|---|---|---|
| F1 | OK | 15 | True | 9 | 3 | 0 (`SHIFT_RUNNER_OK`) |
| F2 | OK | 15 | True | 9 | 3 | 0 (`SHIFT_RUNNER_OK`) |

Both runs processed 36/36 tickets; the auditor matched expectations on all 15 audited tickets including the 3 fabricated-code traps. The correctness story is unchanged — the fix touched retrieval only.

## 7. Receipt paths (Ace, `C:\ProgramData\Fang\contextcon-build\`)

Per run — `shift_runs\<dir>\shift_receipt.json`, `comparison_table.json`, `comparison_table.md`, `auditor_traces_summary.md`, `traces\`; log `logs\<name>.log`; launch receipt `contextcon-<name>.receipt.json` (build root):

| Run | Out dir | Log | Launch receipt (PID, launched) | Datapack |
|---|---|---|---|---|
| Setup F | — | `logs\exp-setup-f.log` | `contextcon-exp-setup-f.receipt.json` (PID 19628, 14:10:47 EST) | `exp\datapack-f.json` → `37051ef8-f3ed-4cc9-9df7-860c403d22a7` (setup receipt `exp\receipt-datapack-f.json`) |
| F1 | `shift_runs\exp_f1` | `logs\exp-f1.log` | `contextcon-exp-f1.receipt.json` (PID 19764, 14:12:02 EST) | `37051ef8-f3ed-4cc9-9df7-860c403d22a7` |
| F2 | `shift_runs\exp_f2` | `logs\exp-f2.log` | `contextcon-exp-f2.receipt.json` (PID 12768, 14:23:03 EST) | same as F1 (grown by F1) |

Code: variant `crew\shift_runner_kbfix.py` (local copy `~/workspace/contextcon-experiment/shift_runner_kbfix.py`); original `crew\shift_runner.py` untouched. Wrappers: `exp-setup-f.ps1`, `exp-f1.ps1`, `exp-f2.ps1` (build root). Calibration probe: `exp\probe_kb.py`, output `exp\probe-kb-fix.json` (local copy of the script in `~/workspace/contextcon-experiment/probe_kb.py`).

**The variant diff** (vs original `shift_runner.py`): a pure insertion of 36 lines at one site — in Step 2 (cold-reader lookup), after the `memory_search` stage and before the `memory_get_all(promoted=True)` tertiary stage: a comment block plus one `knowledgebase_search` call (verbatim cold query, limit 15, cold-reader agent), row collection via the existing `_collect_memory_rows(..., include_kb=True)`, `_source_bucket = "knowledge_base"` tagging for those rows, and the unchanged `_select_verified_fix_for_cold_reader` over them, adopted only if it hits. No other lines added, removed, or modified; the file compiles clean (`py_compile`).

## 8. Verdict

**The fix works — completely, against the sealed bars.** One added retrieval stage (an explicit `knowledgebase_search` in the cold path) takes repeat cold-read hits from a structurally pinned **14/22 (0 promoted-surface hits)** to **22/22 (17 promoted-surface hits)**, in a fresh datapack and again in the grown datapack, with the auditor, the trap families, and the efficiency story all intact or improved. The diagnosed mechanism is confirmed by the cure: the promoted founder fixes were always in the Knowledge Base; the cold path simply never asked it. Every repeat now resolves from the one audited, promoted founder record — which is the behavior the Shared Shift design claimed all along.

Two honest footnotes:
1. **A second defect remains, deliberately unfixed (one-variable rule):** `memory_get_all(promoted=True)` returns rows under a `promoted_memories` key that `_collect_memory_rows` does not collect, so the tertiary fallback still yields 0 rows. It is now moot for the cold path (the KB stage fires before it and hits), but any other consumer of that fallback inherits the dead letter. Worth a separate, sealed repair if Fang wants the belt-and-suspenders path alive.
2. **Scope of the claim:** this is the same 36-ticket synthetic battery and the same crew; 22/22 is a statement about this fixture set on this datapack service, not a universal retrieval guarantee. What generalizes is the mechanism and its fix pattern: if a promote gate moves records across surfaces, every read path must be re-pointed at the destination surface explicitly — a fallback that "also checks promoted" is not evidence it can see them.

**Thermal log:** pre-F1 live read 87 °C package (14:11:51 EST; the Bull Shark Medical Glimmer lane was concurrently active — health sampler showed the same 87 °C) → F1 launched 14:12:02 EST. Pre-F2 read at 14:20:00 EST showed **96 °C** — F2 was **held**; re-reads at 14:21:55 and 14:22:46 EST showed a stable 88 °C → F2 launched 14:23:03 EST. No run was launched at ≥ 90 °C, and the medical lane's processes were never touched.

**Rails held:** synthetic data only; Meko key untouched and never printed; original crew code unmodified; nothing published, submitted, or posted — results return to Fang first (this file).
