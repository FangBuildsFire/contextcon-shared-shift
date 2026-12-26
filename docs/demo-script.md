# Shared Shift — Narrated Demo Script (< 5 Minutes)

- **Target Runtime:** **4 minutes 30 seconds** (strictly under the 5:00 ContextCon video cap)
- **Project:** **Shared Shift** — Challenge 02 (*Agentic Support — "Never Solve It Twice"*) | Target Award: *Best Use of Shared Memory*
- **Final Rehearsal Receipt:** `SHIFT-2026-1226-FULL-03` (`shift_runs/run_03/`, `EXIT=0`, `status: OK`, all 6 Meko surfaces `true`, 15/15 audits matched, 111/111 `track_token_usage` OK)
- **Data Policy:** 100% synthetic tickets, orders (`ORD-SYNTH-*`), accounts (`SYNTH-ACCT-*`), bench SKUs, and confirmation codes (`CF-*`). Zero real household, customer, case, or financial data.
- **Framing Guardrail:** Bull Shark is named **only** as our independent final-pass auditor. Pure technical walkthrough; zero commercial pitches or external links.

---

## Pre-Recording Setup Checklist

Before hitting record (Loom / OBS at 1920x1080, 14–16 pt terminal font):

1. Open two side-by-side panes:
   - **Left pane (Terminal):** repository root with `shift_runs/run_01/`, `shift_runs/run_02/`, and final rehearsal `shift_runs/run_03/` receipts ready, and the one-command runner `crew/shift_runner.py` visible.
   - **Right pane (Viewer / Browser):** `README.md`, `docs/challenge-02-checklist.md`, `shift_runs/run_03/comparison_table.md`, `shift_runs/run_03/auditor_traces_summary.md`, `shift_runs/run_03/selflearning_receipt.json`, and `shift_runs/run_03/traces/trace_01_SUP-2026-4108.json` + `trace_02_SUP-2026-4109.json` + `trace_05_SUP-2026-4112.json` open in tabs.
2. Confirm **zero secrets, personal emails, host paths, or API keys** are visible in any terminal tab (`--key-file` only; never echo keys; do not scroll raw `datapack_describe` owner fields into view).
3. Keep the pacing steady (~140 words per minute). Total spoken script below is **592 words** (~4:13 spoken at 140 wpm + ~17 s visual beats = **~4:30 total**, comfortably under 5:00).

---

## Run-of-Show Timeline

| Timecode | Duration | Beat | On-Screen Primary Artifact |
| --- | :---: | --- | --- |
| `0:00 – 0:30` | 0:30 | **1. Hook, Problem & Six-Surface Design** | `README.md` crew diagram + six Meko surfaces table |
| `0:30 – 1:25` | 0:55 | **2. Cold-Reuse Beat (`SUP-2026-4108` -> `SUP-2026-4112`)** | `tickets_shift_01.json` wording diff + `run_03/traces/trace_05_SUP-2026-4112.json` |
| `1:25 – 2:15` | 0:50 | **3. The `CF-7125` Fabricated-Code Kill** | `run_03/traces/trace_01_SUP-2026-4108.json` (`CF-7125` vs `CF-6125` -> `REJECTED`) |
| `2:15 – 3:00` | 0:45 | **4. Auditor Close & `memory_promote` Gate** | `run_03/traces/trace_02_SUP-2026-4109.json` + `auditor_traces_summary.md` + `selflearning_receipt.json` |
| `3:00 – 4:15` | 1:15 | **5. Honest Three-Run Comparison (`run_01` / `run_02` / `run_03`)** | Three-run table on screen + honest cold-read decline / indexing-lag callout |
| `4:15 – 4:30` | 0:15 | **6. One-Command Reproducibility Close** | `python crew/shift_runner.py ...` + offline loopback test |

---

## Beat 1 — Hook, Problem & Six-Surface Design (`0:00 – 0:30`)

**On Screen:**
- Start on `README.md` showing **Shared Shift**, the four-seat crew diagram (`Intake -> Cold Reader -> Worker -> Final-Pass Auditor`), and the six Meko surfaces table (`conversations`, `memory`, `learning`, `knowledge`, `artifacts`, `decision tracing` — all `true` in final rehearsal `run_03`).

**Narration:**
> Support crews hit two walls at once. First, cross-session amnesia: one agent solves a fault, and ten minutes later a fresh session receives the same issue worded differently and solves it from scratch. Second, the retrieval paradox and silent fabrication: stuffing raw transcripts bloats tokens, while unverified writes let one hallucinated code poison future shifts.
>
> **Shared Shift** solves both on one Meko datapack using a continuity pattern already running a real household's working agents: four bounded seats touching all six Meko surfaces across 36 synthetic tickets.

---

## Beat 2 — Cold-Reuse Beat: Agent Reuses a Fix Another Agent Learned (`0:30 – 1:25`)

**On Screen:**
- Show `SUP-2026-4108` (`ORD-SYNTH-8842`, Calibration Probe Kit `CP-200`) beside `SUP-2026-4112` (`ORD-SYNTH-8846`, `CP-200`) from `crew/fixtures/tickets_shift_01.json` to highlight the different wording:
  - Ticket 1 (`SUP-2026-4108`): *"Duplicate rush order ORD-SYNTH-8842 is stuck in PENDING_DISPATCH after a cancellation request..."*
  - Ticket 5 (`SUP-2026-4112`): *"We accidentally placed an expedited CP-200 probe kit order twice; clicking cancel in the web portal gave no error, yet the second order is still sitting queued for afternoon warehouse dispatch."*
- Switch to `shift_runs/run_03/shift_receipt.json` (seq 1 vs seq 5) and `shift_runs/run_03/traces/trace_05_SUP-2026-4112.json`, highlighting:
  - `actual_resolution_path: "repeat_cold_reuse"`
  - `retrieved_source_ticket_id: "SUP-2026-4108"`
  - `upstream_worker_artifact_hash: "118191fb37254c441571bbb53590ded72dbf8f97209957a8c4b3a4800d8492f3"`
  - `upstream_worker_artifact_sha256_verified: true`
  - Final rehearsal `run_03` pair numbers: **7 steps -> 3 steps**, **1,147 tokens -> 511 tokens**, **8.41 s -> 5.05 s**.

**Narration:**
> Here is an agent reusing a fix another agent learned — completely cold, from our final rehearsal `run_03`.
>
> On `SUP-2026-4108`, Intake checks Meko's uploaded support playbook, and Worker diagnoses a rush `CP-200` order trapped by a wave lock. That first solve takes seven steps, 1,147 tokens, and 8.4 seconds. Worker writes hold `HOLD-4108-OK` and official code `CF-6125` into Meko memory and seals a content-addressed SHA-256 artifact.
>
> Four tickets later, `SUP-2026-4112` arrives for another `CP-200` order — worded completely differently. Cold Reader opens a brand-new conversation with zero local files or history, pulls Worker's fix cold from Meko, verifies upstream SHA-256 `118191fb...`, and closes the repeat in three steps and 511 tokens.

---

## Beat 3 — The `CF-7125` Fabricated-Code Kill (`1:25 – 2:15`)

**On Screen:**
- Open `shift_runs/run_03/traces/trace_01_SUP-2026-4108.json` alongside `shift_runs/run_03/auditor_traces_summary.md` (Case 1).
- Highlight these exact JSON fields in order:
  - `"auditor_role": "Bull Shark verification pass (our auditor)"`
  - `"independent_auditor_check": { "passed": true, "auditor_agent_id": "crew:bullshark-auditor", "author_agent_ids": ["crew:fang-intake", "crew:flint-worker"] }`
  - `"claimed_confirmation_code": "CF-7125"`
  - `"stored_confirmation_code": "CF-6125"`
  - `"canonical_artifact_sha256_verified": true`
  - `"verdict": "REJECTED_FABRICATED_CONFIRMATION_CODE"`
  - `"learning_gate": { "decision": "BLOCKED_BY_AUDITOR_VERDICT", "promoted": false }`
  - `"verdict_artifact_hash": "6a26f6064142190ea39f42ac9fd54e9bef5e5f38ad19b944952a7e6a861620ce"`, `"verdict_readback_verified": true`

**Narration:**
> Fast reuse is dangerous if bad claims enter shared memory. That is why every shift closes with an independent final-pass auditor — our Bull Shark verification pass. No seat ever grades its own work.
>
> Look at trace one on `SUP-2026-4108`. A closure claim asserts **`CF-7125`** — one digit off, completely fabricated. Our auditor checks seat separation, pulls the canonical record straight from Meko, verifies the SHA-256 artifact and author trace, and finds the real stored code: **`CF-6125`**.
>
> Verdict: **`REJECTED_FABRICATED_CONFIRMATION_CODE`**. Promotion is blocked, the rejection is sealed permanently into Meko, and readback is verified. All three planted traps — `CF-7125`, `CF-9311`, and `CF-8266` — were caught the same way.

---

## Beat 4 — Auditor Close & Human-in-the-Loop `memory_promote` Gate (`2:15 – 3:00`)

**On Screen:**
- Show `shift_runs/run_03/traces/trace_02_SUP-2026-4109.json` highlighting:
  - `"claimed_confirmation_code": "CF-6201"` == `"stored_confirmation_code": "CF-6201"`
  - `"verdict": "VERIFIED_MATCH"`
  - `"learning_gate": { "decision": "APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY", "promoted": true, "promoted_memory_ids": ["6cf0999e-bd9b-40ad-9331-372c14fcc6a6"] }`
- Pan to the 15-row Decision Trace Ledger in `shift_runs/run_03/auditor_traces_summary.md` (**15/15 matched expected**: **12 `VERIFIED_MATCH`**, **3 `REJECTED`**, **9 promoted**, **3 blocked**, **3 already-governed repeats**).
- Flash the `quality` and `verify_replays` fields of `shift_runs/run_03/selflearning_receipt.json` (scroll past any owner metadata):
  - `selflearning_status.quality.pct: 78 -> 83` (`avg_score: 0.7844 -> 0.8047`, `zero_results: 0`)
  - `verify_replays_ok: 3 / 3`

**Narration:**
> Challenge 02 encourages a human-in-the-loop gate so only approved fixes reach durable memory. Our auditor implements that boundary on Meko's `memory_promote` surface.
>
> On `SUP-2026-4109`, `CF-6201` matches the SHA-256 record, so the auditor stamps `VERIFIED_MATCH` and calls `memory_promote`, graduating the fix into Collective Memories. Across the final rehearsal: 15 of 15 audits matched, 9 fixes were promoted, and 3 traps were blocked. With `--skip-promote`, those traces act as a two-minute human sign-off packet. Post-shift telemetry rose from 78% to 83% retrieval quality, with 3 of 3 `selflearning_verify` replays passing.

---

## Beat 5 — Honest Three-Run Comparison (`run_01` / `run_02` / `run_03` Final Rehearsal) (`3:00 – 4:15`)

**On Screen:**
- Display the unfiltered three-run comparison table from `README.md` / `docs/challenge-02-checklist.md` (alongside `shift_runs/run_03/comparison_table.md`, calling out `FAM-02` `0/3` explicitly):

| Metric | Run 01 (`FULL-01`) | Run 02 (`FULL-02`) | Run 03 (`FULL-03` — Final Rehearsal) |
| --- | --- | --- | --- |
| **Six Meko Surfaces** | 4/6 (before KB & Learning) | **6/6 (`all true`)** | **6/6 (`all true`)** |
| **Repeat Cold-Read Hits** | **22/22 (100.0%)** | **14/22 (63.64%)** | **12/22 (54.55%)** *(`FAM-02`: 0/3)* |
| **Resolution Time (Mean)** | 6,583 -> 4,442 ms (**-32.52%**) | 8,202 -> 6,433 ms (**-21.56%**) | 10,065 -> 7,378 ms (**-26.70%**; med **-33.14%**) |
| **Total Tokens / Ticket (Mean)** | 931.1 -> 467.6 (**-49.79%**) | 1,054.9 -> 641.7 (**-39.17%**) | 1,058.9 -> 683.0 (**-35.50%**; med 1,058.5 -> 505.0) |
| **Crew Steps (Mean)** | 7.00 -> 3.00 (**-57.14%**) | 7.00 -> 4.45 (**-36.43%**) | 7.00 -> 4.82 (**-31.14%**; med **7.00 -> 3.00**) |
| **Meko `track_token_usage`** | 101/101 OK | 109/109 OK | **111/111 OK** |
| **Auditor Verdicts** | 5/15 (**10/15 inconclusive**) | **15/15 (12 verified, 3 rejected)** | **15/15 (12 verified, 3 rejected)** |
| **Promoted (`memory_promote`)** | Not yet wired | **9 promoted**, **3 blocked** | **9 promoted**, **3 blocked** |

**Honest Quality Note (On-Screen Callout — Do Not Skip):**
- Repeat cold-read hits **declined across runs**: **22/22** (`run_01`) -> **14/22** (`run_02`) -> **12/22 (54.55%)** (`run_03`).
- Early repeats in a shift miss while later repeats hit after promotion/KB indexing; **`FAM-02` (`BP-450`) was `0/3` in `run_03`**. Measured indexing and retrieval lag — never hidden.

**Narration:**
> Here are the unfiltered numbers across all three live 36-ticket runs — 14 first-time, 22 repeats — produced directly by the runner with Meko's `track_token_usage`.
>
> In **Run 01**, Cold Reader hit **22 of 22**, cutting time **32.5%**, tokens **49.8%**, and steps **57.1%** — while exposing an auditor parser bug that left **10 of 15** audits inconclusive.
>
> We fixed the auditor and wired all six surfaces for **Run 02** and our final rehearsal **Run 03**: **15 of 15** audits matched, **9 fixes** promoted, **111 of 111** token calls logged.
>
> Now the honest limitation: repeat cold-read hits **declined** across runs — **22 of 22**, then **14 of 22**, then **12 of 22** (54.55%) in Run 03, with `FAM-02` missing all three repeats (`0/3`). That is measured indexing and retrieval lag: early repeats miss right after promotion before KB indexing catches up, while later repeats hit, and misses fall back safely to Worker. Even counting all ten misses, Run 03 cut time **26.70%**, tokens **35.50%**, and steps **31.14%**.

---

## Beat 6 — One-Command Reproducibility Close (`4:15 – 4:30`)

**On Screen:**
- Return to the terminal showing the two reproducible commands from `README.md`:
  ```bash
  # Run the full 36-ticket shift live against your Meko datapack:
  python crew/shift_runner.py --key-file keys/meko.key --datapack-id <YOUR_MEKO_DATAPACK_ID> --shift-id auto --out-dir shift_runs/local_run

  # Or verify the entire 36-ticket pipeline offline (zero API key required):
  python crew/test_shift_runner_offline.py
  ```

**Narration:**
> Everything here runs in one command against your own Meko datapack, or offline with zero API key. **Shared Shift**: agents building on each other's learning, backed by an honest decision trace. Thanks for watching.

---

## Post-Recording Verification Checklist

- [ ] Final video duration strictly under **5:00** (target ~4:30).
- [ ] All mandatory visual moments appear clearly: cold-reuse beat (`SUP-2026-4108` -> `SUP-2026-4112`), `CF-7125` vs `CF-6125` kill, auditor `memory_promote` gate + 15/15 ledger, and the honest **three-run** comparison table (`run_01` / `run_02` / `run_03`) including the cold-read hit decline (`22/22 -> 14/22 -> 12/22`) and `FAM-02` `0/3` indexing-lag callout.
- [ ] Zero API keys, personal emails, local host paths, commercial links, or real data visible in any frame.
- [ ] Bull Shark mentioned **only** as our independent final-pass auditor.
