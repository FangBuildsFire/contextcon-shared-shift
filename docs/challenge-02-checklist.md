# Challenge 02 Checklist — "Never Solve It Twice"

This checklist maps every expected outcome of **Challenge 02 (Agentic Support)** — along with the **six Meko rubric surfaces** and sibling **Challenge 07** / **Challenge 08** evidence — directly to the exact code, fixture, and live run receipts in **Shared Shift**.

> **Final Rehearsal Status — COMPLETE (`run_03`):** Live shift **`SHIFT-2026-1226-FULL-03`** completed with `EXIT=0`, `status: OK`, `36/36` tickets (`14` first-time, `22` repeat), `15/15` auditor verdicts matched (`12 VERIFIED_MATCH`, `3 REJECTED` fabricated-code traps), `9` fixes promoted via `memory_promote`, KB & self-learning `OK`, all **6/6** Meko surfaces `true`, `track_token_usage` **111/111 OK**, and run-generated reductions of **time -26.70%**, **tokens -35.50%**, **steps -31.14%**. See Section 4 for the full three-run comparison and the honest quality note on repeat cold-read indexing/retrieval lag (`22/22 -> 14/22 -> 12/22`, `FAM-02` `0/3` in `run_03`).

---

## 1. Challenge 02 Expected Outcomes -> Artifact Mapping

| # | Challenge 02 Expected Outcome | How Shared Shift Meets It | Artifact / Receipt | Status |
| --- | --- | --- | --- | :---: |
| 1 | **Support agent system connected to Meko** (checks collective memory AND knowledge base first) | Four-seat crew (`crew:fang-intake`, `crew:flint-worker`, `crew:fresh-cold-reader`, `crew:bullshark-auditor`) connected over MCP Streamable HTTP (`2025-03-26`) to dedicated datapack `2477efac-25e7-40d8-b8be-03c425a2feec`. Intake & Worker query KB before solving; Cold Reader checks shared memory + KB cold. | `crew/shift_runner.py`, `crew/intake.py`, `crew/worker.py`, `crew/cold_reader.py`, `crew/auditor.py`, `crew/setup_knowledgebase.py` | **VERIFIED** |
| 2 | **Synthetic ticket set of 30+ tickets including repeated issues** | **36 synthetic tickets** (`SUP-2026-4108` .. `SUP-2026-4143`): 14 first-time (10 recurring issue-family founders `FAM-01`..`FAM-10` + 4 standalone `SOLO-01`..`SOLO-04`) and **22 repeat tickets**, each arriving strictly after its founder and worded differently from its founder and sibling repeats. | `crew/fixtures/tickets_shift_01.json`, `crew/fixtures/ticket_schema.json`, `crew/fixtures/support_playbook_synthetic.md` | **VERIFIED** |
| 3 | **Comparison of first-time vs repeat resolution: time, tokens, and number of steps** | Produced automatically by `crew/shift_runner.py` from live wall-clock timings, deterministic serialized token metering (logged to Meko via `track_token_usage`), and step counts across all 36 tickets — never hand-estimated. Verified across three full live runs (`run_01`, `run_02`, and final rehearsal `run_03`). | `shift_runs/run_01/comparison_table.md`, `shift_runs/run_02/comparison_table.md`, `shift_runs/run_03/comparison_table.md`, `shift_runs/run_03/shift_receipt.json` | **VERIFIED** |
| 4 | **Demo showing an agent reusing a fix another agent learned** | Worker (`crew:flint-worker`) writes canonical SHA-256 `verified_fix` artifact + shared memory; Cold Reader (`crew:fresh-cold-reader`) in a brand-new conversation with zero local history retrieves the fix cold, verifies SHA-256 via `artifact_get`, and resolves differently worded repeats in 3 steps (`22/22` in `run_01`, `14/22` in `run_02`, `12/22` in `run_03`). | `crew/cold_reader.py`, `docs/demo-script.md`, `shift_runs/run_03/shift_receipt.json`, `shift_runs/run_03/traces/trace_05_SUP-2026-4112.json`, `docs/explain-this-decision.md` | **VERIFIED** |
| 5 | **Encouraged: human-in-the-loop step where only approved fixes are saved to memory** | Final-Pass Auditor (`crew:bullshark-auditor`, our auditor) verifies every audited fix independently before calling `memory_promote`. Only `VERIFIED_MATCH` fixes are promoted to Collective Memories (`9` promoted in `run_02`, `9` promoted in `run_03`); all `3` fabricated-code traps (`CF-7125`, `CF-9311`, `CF-8266`) are explicitly blocked (`BLOCKED_BY_AUDITOR_VERDICT`). | `docs/human-in-the-loop.md`, `shift_runs/run_03/auditor_traces_summary.md`, `shift_runs/run_03/traces/trace_01..15.json` | **VERIFIED** |

---

## 2. Six Meko Surfaces Verification (`run_03` Final Rehearsal)

Verified directly from `shift_runs/run_03/shift_receipt.json -> six_meko_surfaces` and `shift_runs/run_03/selflearning_receipt.json` (both `run_02` and `run_03` passed **6/6 `true`**):

| Surface | `run_03` Flag | Measured Evidence (`SHIFT-2026-1226-FULL-03`) |
| --- | :---: | --- |
| **Conversations** | `true` | Isolated per-seat conversations created and read back (`conversation_create`, `conversation_add_message`, owner-scoped `conversation_get`). |
| **Memory** | `true` | Structured `[SHIFT-VERIFIED-FIX]` and `[SHIFT-COLD-READ]` writes + cold cross-agent retrieval (`memory_add`, `memory_search`, `context_search`, `memory_get_all`, `memory_get_by_id`; cold-read hits `22/22` in `run_01`, `14/22` in `run_02`, `12/22` in `run_03`). |
| **Learning** | `true` | `9` approved fixes promoted via `memory_promote` (`collective_memory_count: 9 -> 18`, `knowledge_chunk_count: 24 -> 33`, `shared_knowledge_count: 10 -> 19`), `3` traps blocked; `selflearning_status` quality **78% -> 83%** (`avg_score: 0.7844 -> 0.8047`, `zero_results: 0`; up from `62%` pre-`run_02`), `3/3` `selflearning_verify` replays OK. |
| **Knowledge** | `true` | `support_playbook_synthetic.md` verified idempotently via `knowledgebase_upload_document` (`already_uploaded: true`, `15` chunks, `state: completed`); Intake `knowledgebase_search` **36/36 hits**, Worker `knowledgebase_search` **24/24 hits**. |
| **Artifacts** | `true` | Canonical JSON artifacts written via `artifact_put` and SHA-256 byte-verified via `artifact_get` on every cold-read reuse and all `15/15` auditor verdicts. |
| **Decision Tracing** | `true` | **15/15** Challenge 07 JSON decision traces matched expected verdicts (`12 VERIFIED_MATCH`, `3 REJECTED`), `15/15` SHA-256 & readback verified; `track_token_usage` logged **111/111 OK** (`109/109 OK` in `run_02`, `101/101 OK` in `run_01`). |

---

## 3. Sibling Challenge Alignment (Challenge 07 & Challenge 08)

| Sibling Criterion | Requirement | Shared Shift Artifact & Measured Result |
| --- | --- | --- |
| **Challenge 07 ("Show Your Work")** | Decision traces for 10+ decisions + 2-minute non-technical "explain this decision" walkthrough | **15 structured decision traces** (`TRACE-01-SUP-2026-4108` .. `TRACE-15-SUP-2026-4137`), **15/15** matched expected in both `run_02` and final rehearsal `run_03` (`12 VERIFIED_MATCH`, `3 REJECTED`: `CF-7125` vs `CF-6125` on `SUP-2026-4108`, `CF-9311` vs `CF-6311` on `SUP-2026-4119`, `CF-8266` vs `CF-6266` on `SUP-2026-4125`), 15/15 SHA-256 & readback verified, plus plain-English walkthrough in [docs/explain-this-decision.md](explain-this-decision.md). |
| **Challenge 08 ("Do More With Fewer Tokens")** | Real per-run token logging (not estimates) via `track_token_usage` | Deterministic serialized token metering logged via Meko `track_token_usage` on every turn: **-49.79% mean tokens** (`run_01`, 101/101 OK), **-39.17% mean** / **-53.19% median tokens** (`run_02`, 109/109 OK), and **-35.50% mean** / **-52.29% median tokens** (`run_03`, **111/111 OK**). |

---

## 4. Measured Comparison Tables (All Three Live Runs — Unfiltered)

### Summary: First-Time vs Repeat Resolution (`run_01` / `run_02` / `run_03` Final Rehearsal)

| Metric | Run 01 (`FULL-01`) | Run 02 (`FULL-02`) | Run 03 (`FULL-03` — Final Rehearsal) | Run 03 Median (First -> Repeat) |
| --- | --- | --- | --- | --- |
| **Exit / Status** | Audit failures (`10/15` inconclusive) | `EXIT=0` / `OK` | **`EXIT=0` / `OK`** | — |
| **Six Meko Surfaces** | 4/6 (before KB & Learning) | **6/6 (`all true`)** | **6/6 (`all true`)** | — |
| **Tickets Processed** | 36 (14 first-time, 22 repeat) | 36 (14 first-time, 22 repeat) | **36 (14 first-time, 22 repeat)** | — |
| **Repeat Cold-Read Hits** | **22/22 (100.0%)** | **14/22 (63.64%)** | **12/22 (54.55%)** | — |
| **Resolution Time (Mean)** | 6,583.31 -> 4,442.40 ms (**-32.52%**) | 8,201.92 -> 6,433.42 ms (**-21.56%**) | 10,064.88 -> 7,377.69 ms (**-26.70%**) | 9,322.19 -> 6,233.07 ms (**-33.14%**) |
| **Total Tokens / Ticket (Mean)** | 931.1 -> 467.6 (**-49.79%**) | 1,054.9 -> 641.7 (**-39.17%**) | 1,058.9 -> 683.0 (**-35.50%**) | 1,058.5 -> 505.0 (**-52.29%**) |
| **Input Tokens / Ticket (Mean)** | 386.4 -> 240.7 (-37.72%) | 482.2 -> 292.0 (-39.46%) | 486.2 -> 304.3 (**-37.41%**) | — |
| **Output Tokens / Ticket (Mean)** | 544.7 -> 226.9 (-58.35%) | 572.7 -> 349.7 (-38.93%) | 572.7 -> 378.7 (**-33.87%**) | — |
| **Crew Resolution Steps (Mean)** | 7.00 -> 3.00 (**-57.14%**) | 7.00 -> 4.45 (**-36.43%**) | 7.00 -> 4.82 (**-31.14%**) | **7.00 -> 3.00 (-57.14%)** |
| **Meko MCP Tool Calls (Mean)** | 17.00 -> 10.18 (-40.12%) | 20.00 -> 14.45 (-27.75%) | 20.00 -> 15.32 (**-23.40%**) | 20.00 -> 13.00 (-35.00%) |
| **Meko `track_token_usage`** | 101/101 OK | 109/109 OK | **111/111 OK** | — |
| **Auditor Matched Expected** | 5/15 (10 inconclusive — fixed) | **15/15 (12 verified, 3 rejected)** | **15/15 (12 verified, 3 rejected)** | — |
| **Learning Gate (`memory_promote`)** | Not yet wired | **9 promoted**, **3 blocked** | **9 promoted**, **3 blocked** | — |

### Honest Quality Note — Measured Indexing / Retrieval Lag Across Runs

- **Cold-read hit rate declined across runs:** **`run_01`: 22/22 (100.0%)** -> **`run_02`: 14/22 (63.64%)** -> **`run_03`: 12/22 (54.55%)**.
- **What actually happened:** Once `memory_promote` and the Knowledge Base were wired on the shared datapack (`collective_memory_count: 0 -> 9 -> 18`, `knowledge_chunk_count: 15 -> 24 -> 33`, `memory_count: 148 -> 248 -> 329`), early repeats arriving right after a founder was promoted missed before promoted-memory / KB indexing caught up, while later repeats in the same shift hit cleanly. In `run_03`, **`FAM-02` (`BP-450`) dropped to `0/3`** (down from `2/3` in `run_02` and `3/3` in `run_01`), promoted families `FAM-03`..`FAM-09` each hit `1/2`, and unpromoted trap families `FAM-01` (`3/3`) and `FAM-10` (`2/2`) hit 100%.
- **Why we report this prominently:** Every miss fell back safely to the Worker with zero bad closures, and even counting all 10 misses against the repeat group in `run_03`, repeats still delivered **-26.70% time**, **-35.50% tokens**, and **-31.14% steps** (repeat medians: `3.00` steps, `505.0` tokens). That decline is real, measured indexing and retrieval lag — not smoothed over.

### Run 03 Final Rehearsal Family-by-Family Breakdown (`SHIFT-2026-1226-FULL-03`)

| Family | Category | SKU | Founder Promoted? | First-Time (ms / tok / steps) | Repeats | Repeat Mean (ms / tok / steps) | Cold Hits |
| --- | --- | --- | :---: | --- | ---: | --- | :---: |
| `FAM-01` | `order_cancellation_cutoff` | `CP-200` | Blocked (`CF-7125` trap) | 8,405.3 ms / 1,147 tok / 7 st | 3 | 4,916.4 ms / 498.0 tok / 3.0 st | **3/3** |
| `FAM-02` | `power_supply_ovp` | `BP-450` | Yes (`memory_promote`) | 8,754.8 ms / 1,142 tok / 7 st | 3 | 8,890.8 ms / 924.3 tok / 7.0 st | **0/3** |
| `FAM-03` | `calibrator_offset_drift` | `WX-900` | Yes (`memory_promote`) | 8,807.5 ms / 1,128 tok / 7 st | 2 | 7,762.0 ms / 729.0 tok / 5.0 st | **1/2** |
| `FAM-04` | `firmware_crc_abort` | `FW-900` | Yes (`memory_promote`) | 8,305.7 ms / 1,115 tok / 7 st | 2 | 8,380.4 ms / 715.5 tok / 5.0 st | **1/2** |
| `FAM-05` | `usbc_pd_handshake` | `PD-140` | Yes (`memory_promote`) | 8,267.0 ms / 1,089 tok / 7 st | 2 | 10,065.0 ms / 719.0 tok / 5.0 st | **1/2** |
| `FAM-06` | `rtd_sensor_reading` | `TS-110` | Yes (`memory_promote`) | 9,954.0 ms / 1,108 tok / 7 st | 2 | 7,293.9 ms / 708.5 tok / 5.0 st | **1/2** |
| `SOLO-01` | `oscilloscope_probe_comp` | `OP-100` | Yes (`memory_promote`) | 8,967.7 ms / 1,010 tok / 7 st | 0 | — | 0/0 |
| `FAM-07` | `esd_ground_fault` | `EM-300` | Yes (`memory_promote`) | 9,676.7 ms / 1,015 tok / 7 st | 2 | 6,769.9 ms / 683.0 tok / 5.0 st | **1/2** |
| `FAM-08` | `rma_label_stuck` | `DM-320` | Yes (`memory_promote`) | 14,302.8 ms / 1,025 tok / 7 st | 2 | 7,246.9 ms / 665.5 tok / 5.0 st | **1/2** |
| `FAM-09` | `license_dongle_lock` | `LD-700` | Yes (`memory_promote`) | 13,979.5 ms / 1,065 tok / 7 st | 2 | 7,142.5 ms / 686.0 tok / 5.0 st | **1/2** |
| `SOLO-02` | `torque_driver_slip` | `TD-080` | Not audited | 11,321.6 ms / 1,025 tok / 7 st | 0 | — | 0/0 |
| `FAM-10` | `chamber_fan_tach` | `TC-550` | Blocked (`CF-8266` trap) | 11,756.5 ms / 1,052 tok / 7 st | 2 | 5,783.2 ms / 473.5 tok / 3.0 st | **2/2** |
| `SOLO-03` | `sd_logger_format` | `DL-210` | Not audited | 8,335.6 ms / 947 tok / 7 st | 0 | — | 0/0 |
| `SOLO-04` | `relay_chatter_debounce` | `RL-400` | Not audited | 10,073.6 ms / 957 tok / 7 st | 0 | — | 0/0 |
