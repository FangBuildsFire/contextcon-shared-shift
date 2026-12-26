# ContextCon "Shared Shift" — Cold-Hit Experiment RESULTS

**Experiment executed:** 2026-12-26, 13:04–14:05 EST, on Ace via FangLaunchQueue. Brief sealed 13:03 EST (before any datapack creation or run). All numbers below are taken from the runs' own receipts on Ace (paths in §8); nothing is hand-computed except the cross-run tables, which are transcribed from those receipts.

## 1. Sealed predictions (copied verbatim from BRIEF.md, locked 2026-12-26 13:03 EST)

> - **Arm A** (fresh datapack, unmodified code): **≥ 18/22** cold hits if H1 (growth) is the main cause.
> - **Arm B1** (fresh datapack, shift-scoped query variant): **≥ 18/22**.
> - **Arm B2** (scoped variant, SAME datapack as B1 after B1's writes — grown): **≥ 16/22** if scoping defeats growth.
> - **Arm C** (conditional — only if Arm A lands ≤ 14/22, i.e. H1 wrong): unmodified code + settle/retry on miss, fresh datapack: **≥ 18/22** if H2 is the main cause.
> - Decision rule: A ≥ 18/22 → H1 supported. A ≤ 14/22 → H1 rejected as main cause; run Arm C to test H2. B2 ≥ 16/22 with B1 ≥ 18/22 → scoping defeats growth (H1 mechanism confirmed AND remediated). Intermediate A (15–17/22) → H3 territory; grade as partial and say so.

## 2. Headline results

| Run | Code | Datapack | Cold hits | vs prediction |
|---|---|---|---|---|
| Baseline run_01 | pre-wiring (no promote gate) | shared (near-fresh) | **22/22 (100%)** | — |
| Baseline run_02 | current | shared (grown ×1) | **14/22 (63.6%)** | — |
| Baseline run_03 | current | shared (grown ×2) | **12/22 (54.5%)** | — |
| **Arm A** | unmodified | **fresh** `contextcon-exp-a` | **14/22 (63.6%)** | predicted ≥18 if H1 → **FAILED** |
| **Arm B1** | shift-scoped query | **fresh** `contextcon-exp-b` | **14/22 (63.6%)** | predicted ≥18 → **FAILED** |
| **Arm B2** | shift-scoped query | same dp-b, **grown** by B1 | **14/22 (63.6%)** | predicted ≥16 if scoping defeats growth → **FAILED** |
| **Arm C** | settle/retry (triggered by A ≤ 14) | **fresh** `contextcon-exp-c` | **14/22 (63.6%)** | predicted ≥18 if H2 → **FAILED** |

Every experiment arm landed on exactly **14/22** with the *identical per-family fingerprint* as run_02. That stability is the finding: the hit rate is pinned by a deterministic within-run mechanism, not by datapack history, query phrasing, or short indexing delays.

## 3. Per-family cold hits (hits / repeats)

| Family | run_01 | run_02 | run_03 | A | B1 | B2 | C |
|---|---|---|---|---|---|---|---|
| FAM-01 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| **FAM-02** | **3/3** | **2/3** | **0/3** | **2/3** | **2/3** | **2/3** | **2/3** |
| FAM-03 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-04 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-05 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-06 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-07 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-08 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-09 | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |
| FAM-10 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| SOLO-01..04 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |
| **Total** | **22/22** | **14/22** | **12/22** | **14/22** | **14/22** | **14/22** | **14/22** |

**FAM-02 callout:** 0/3 in run_03 was the family's worst outing, but in all four experiment runs it scored 2/3 with the same shape as every other family (first repeat misses, later repeats hit). The run_03 0/3 reads as variance on top of the structural pattern, not a FAM-02-specific defect. FAM-01 and FAM-10 are the only families whose repeats hit from the founder record directly — see §5 for why (both are trap families whose founder audits were REJECTED, so their fixes were never promoted).

## 4. Comparison metrics per run (runner-produced means, first-time → repeat)

| Run | Time mean FT → RP (reduction) | Tokens mean FT → RP (reduction) | Steps mean FT → RP (reduction) |
|---|---|---|---|
| run_01 | 6583.31 → 4442.40 ms (**+32.52%**) | 931.14 → 467.55 (**+49.79%**) | 7 → 3 (**+57.14%**) |
| run_02 | 8201.92 → 6433.42 ms (+21.56%) | 1054.93 → 641.68 (+39.17%) | 7 → 4.45 (+36.43%) |
| run_03 | 10064.88 → 7377.69 ms (+26.70%) | 1058.93 → 683.05 (+35.50%) | 7 → 4.82 (+31.14%) |
| Arm A | 8357.49 → 7722.14 ms (+7.60%) | 1050.93 → 640.23 (+39.08%) | 7 → 4.45 (+36.43%) |
| Arm B1 | 7669.71 → 5923.38 ms (+22.77%) | 1057.93 → 647.23 (+38.82%) | 7 → 4.45 (+36.43%) |
| Arm B2 | 8128.71 → 5998.20 ms (+26.21%) | 1061.93 → 647.23 (+39.05%) | 7 → 4.45 (+36.43%) |
| Arm C | 30486.22 → 14468.60 ms (+52.54%) ⚠️ | 1050.93 → 640.23 (+39.08%) | 7 → 4.45 (+36.43%) |

⚠️ **Arm C time figures are NOT comparable.** The retry variant's 20 s settle fires on every legitimate first-time miss as well (the cold check runs for every ticket), inflating C's first-time mean ~4× and making the "reduction" an artifact of the variant, not a performance gain. C's token and step figures are unaffected and match the other arms. Repeats beat first-time on tokens and steps in every run of every arm — the efficiency claim survives; only the hit *rate* is capped.

## 5. Root cause (receipt-proven mechanism)

Per-ticket records in each run's `shift_receipt.json` (`cold_read_hit`, `retrieved_source_ticket_id`, `retrieved_from_bucket`, `audit.memory_promoted`) expose the exact chain, identical in run_02, run_03 (FAM-02 excepted), A, B1, B2, and C:

1. A family's founder ticket is solved by the worker, which writes a `verified_fix` record to the **memory bucket**. The auditor approves it (VERIFIED_MATCH) and the learning gate calls `memory_promote` — the record is **moved out of the memory bucket** into the promoted / Knowledge Base surface. (`memory_promoted: true` on every approved founder.)
2. The family's **first repeat then misses**: the founder's fix is no longer in the memory bucket, and the cold path retrieves **zero** hits from promoted surfaces — every run's `learning_gate_summary` reports `repeat_hits_from_promoted_surfaces: 0`, and every actual hit in every run came from `bucket=memory`.
3. The missed repeat falls back to the worker, which writes a **new** verified_fix for the repeat ticket. Repeat tickets are **not in the fixture's audited set** (`audit={}`), so this record is **never promoted** and stays in the memory bucket.
4. The family's **second repeat hits** — and its `retrieved_source_ticket_id` is the **first repeat's ticket**, not the founder's, in every case (e.g. FAM-03 in Arm A: seq 23 hit, source SUP-2026-4117 = the first repeat; founder was SUP-2026-4110).

The two exceptions prove the rule: **FAM-01 and FAM-10** are trap families — their founder claims were REJECTED by the auditor (`REJECTED_FABRICATED_CONFIRMATION_CODE`, `memory_promoted: false`, 3 blocked promotions per run). Their canonical fixes were therefore never evicted from the memory bucket, and their repeats hit **directly from the founder record** (FAM-01 3/3, FAM-10 2/2, sources = founder tickets).

**Why run_01 scored 22/22:** run_01 executed the pre-wiring runner — its `shift_receipt.json` has **no `learning_gate_summary` and no `knowledge_base_usage`** (both null). There was no promote gate, so no fix was ever evicted and every repeat found the founder's record in memory. The "decline" across run_01 → run_02/03 coincides exactly with the promote-gate wiring landing (Dec 26, 09:36 EST), *not* with datapack growth. The original three-run trend confounded the code change with growth; this experiment separates them.

## 6. Verdict on the hypotheses (graded against the sealed predictions)

- **H1 (memory growth degrades retrieval) — REJECTED as the main cause.** Fresh datapacks reproduce the "declined" 14/22 exactly (Arms A, B1, C), and growing a datapack changes nothing (B2 = B1; run_02 = Arm A). Growth may contribute noise at the margins (run_03's FAM-02 0/3), but it is not the driver.
- **H2 (within-run indexing lag) — REJECTED in its operationalized form.** The locus is indeed within-run, but a bounded 20 s settle + full re-query (Arm C) rescued **zero** additional first repeats — including repeats that fired minutes after the founder's promotion. The record is not "not yet indexed in the memory bucket"; it is **gone from that bucket** (promoted out), and the promoted surface does not give it back to the cold path.
- **H3 (both) — NOT SUPPORTED.** Neither factor, alone or combined, explains the data; a third mechanism does (§5).
- **Actual root cause:** the auditor's `memory_promote` learning gate evicts each approved founder fix from the memory bucket, and cold retrieval over the promoted/KB surface yields no hits (0 promoted-surface hits in all 7 runs examined). The first repeat of each family pays for the eviction; the second repeat free-rides on the first repeat's un-promoted fallback record. Query scoping (Arm B) cannot help — you cannot scope your way to a record that is no longer in the searched bucket. A settle/retry (Arm C) cannot help for the same reason.
- **Fix directions (for Fang/John to commission — NOT done here):** (a) make the cold path explicitly search the Knowledge Base via `knowledgebase_search` (the tool intake/worker already use successfully) instead of relying on `context_search`'s KB bucket; (b) investigate why the `memory_get_all(promoted=True)` fallback never yields the promoted founder record to the selector; (c) if Meko semantics allow, promote-as-copy rather than promote-as-move. Any of these should be sealed and re-run against the same 14/22 fingerprint as the baseline to beat.

## 7. Auditor verdicts per run

| Run | Status | Traces | All audits OK | Promoted | Blocked (traps) |
|---|---|---|---|---|---|
| run_01 | COMPLETED_WITH_AUDIT_FAILURES | 15 | **False** (pre-fix auditor; 10/15 ground-truth inconclusive) | n/a (no gate) | n/a |
| run_02 | OK | 15 | True | 9 | 3 |
| run_03 | OK | 15 | True | 9 | 3 |
| Arm A | OK | 15 | True | 9 | 3 |
| Arm B1 | OK | 15 | True | 9 | 3 |
| Arm B2 | OK | 15 | True | 9 | 3 |
| Arm C | OK | 15 | True | 9 | 3 |

Every experiment run exited 0 (`SHIFT_RUNNER_OK`), processed 36/36 tickets, and the auditor matched expectations on all 15 audited tickets, including rejecting all 3 fabricated-code traps. The correctness story is untouched by the hit-rate cap: every miss fell back to a full worker solve; no ticket ever closed on an unverified claim.

## 8. Receipt paths (Ace, `C:\ProgramData\Fang\contextcon-build\`)

Per run — `shift_runs\<dir>\shift_receipt.json`, `comparison_table.json`, `comparison_table.md`, `auditor_traces_summary.md`, `traces\`; log `logs\<name>.log`; launch receipt `contextcon-<name>.receipt.json` (build root):

| Arm | Out dir | Log | Launch receipt (PID) | Datapack |
|---|---|---|---|---|
| A | `shift_runs\exp_a1` | `logs\exp-a1.log` | `contextcon-exp-a1.receipt.json` (PID 9024, 13:05:13 EST) | `exp\datapack-a.json` → `12cf9912-aaaa-4b16-9c24-65cecb4b5371` |
| B1 | `shift_runs\exp_b1` | `logs\exp-b1.log` | `contextcon-exp-b1.receipt.json` | `exp\datapack-b.json` → `aa2f43a1-04fe-4770-97ad-93531e1e85c5` |
| B2 | `shift_runs\exp_b2` | `logs\exp-b2.log` | `contextcon-exp-b2.receipt.json` (PID 4208, 13:21:44 EST) | same as B1 |
| C | `shift_runs\exp_c1` | `logs\exp-c1.log` | `contextcon-exp-c1.receipt.json` (PID 10596, 13:47:45 EST) | `exp\datapack-c.json` → `761f823a-d651-4ddb-b0a5-647ed6d85fce` |

Code: original `crew\shift_runner.py` (untouched); variants `crew\shift_runner_scoped.py` (2-line diff: `shift_id={shift_id}` token added to the context_search and memory_search query strings — local copies in `~/workspace/contextcon-experiment/`) and `crew\shift_runner_retry.py` (46-line pure insertion: 20 s settle + one re-query of both searches on a double miss, before the promoted fallback). Brief: `exp\BRIEF.md` on Ace = `~/workspace/contextcon-experiment/BRIEF.md`. Baselines: `shift_runs\run_01\`, `run_02\`, `run_03\` (same file set).

**Thermal log:** pre-A sample 48 °C package; pre-B1 48 °C; a mid-B2 sample read 80 °C (under the 90 °C ceiling). Between B2 and C, an unrelated Ollama/Glimmer workload (llama-server, muse-glimmer-1.5, started 13:34 EST by another lane) drove the package to a live-read **95 °C** at 13:43 EST; Arm C was **held** until the load ended and a live LHM read showed **76 °C** (13:47 EST), then launched. No experiment run was launched above 76 °C. The Ace health sampler (`health.jsonl`) stalled after its 13:34 sample during the foreign load; live temps during the hold were read with the sampler's own LHM library via `exp\lhm-read.ps1`.

**Rails held:** synthetic data only; Meko key untouched and never printed; original crew code unmodified; nothing published, submitted, or posted.
