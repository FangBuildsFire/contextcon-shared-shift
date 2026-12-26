# Shared Shift — ContextCon Presentation Deck

> **Export to PDF:** This deck is written as standard Markdown slides separated by `---`. Convert directly to PDF with Marp (`marp docs/presentation.md --pdf -o shared-shift-presentation.pdf`) or Pandoc (`pandoc docs/presentation.md -t beamer -o shared-shift-presentation.pdf`). All data is 100% synthetic.

---

# Shared Shift

### Never Solve It Twice — And Never Close Unverified

- **Event:** ContextCon: Remember Everything (HackerEarth / Yugabyte / Meko)
- **Track:** Challenge 02 — *Agentic Support ("Never Solve It Twice")*
- **Target Award:** *Best Use of Shared Memory* — *"Agents that build on each other's learning, with a clear decision trace story"*
- **Data Policy:** 100% synthetic bench-support dataset (36 tickets, 10 recurring issue families, 15 audited decisions, 3 full live rehearsal runs)

---

## Slide 2 — The Problem

Support crews fail in two opposite directions when sessions reset to zero:

1. **Cross-Session Amnesia**
   - Agent A investigates a hardware fault or fulfillment cutoff and logs the fix.
   - Minutes later, a differently worded repeat ticket lands in a fresh session with zero shared history — and Agent B burns full steps, tokens, and wall-clock time solving it again.
2. **The Retrieval Paradox & Silent Fabrication**
   - Stuffing full shift transcripts into every prompt degrades answer quality and drives token costs up.
   - Writing unverified closures directly into shared memory lets a single fabricated confirmation code (e.g., claiming **`CF-7125`** when the stored record holds **`CF-6125`**) poison every future shift.

**Goal:** Retrieve only the relevant verified slice — and gate what enters durable collective memory.

---

## Slide 3 — Living Proof: Inter-Chat Continuity

Shared Shift is not a throwaway demo architecture.

- The core pattern — a **shared durable registry**, a **cold retrieval gate**, and **independent verification** — is the exact inter-chat continuity design that already runs a real household's working agents across stateless sessions.
- Every fresh session starts clean. Continuity holds only because:
  - Learnings live outside any single chat window in structured shared memory.
  - Incoming work checks the Knowledge Base and prior verified fixes before investigating.
  - Every closure claim is checked against a tamper-evident trace before it counts as done.

Shared Shift packages that proven continuity pattern into a reproducible, 100% synthetic 36-ticket support shift on Meko.

---

## Slide 4 — Crew Design: Four Bounded Seats

One dedicated Meko datapack (`contextcon-shared-shift-2026`). Zero self-grading.

```text
  Ticket --> [1. Intake] --> [2. Cold Reader] --(HIT: 3 steps, SHA-256 OK)--> [4. Final-Pass Auditor]
               (Fang)         (Fresh Session)                                  (Bull Shark — our auditor)
              KB search       Zero prior chat                                  Verifies Meko ground truth,
              + log ticket    context_search                                   rejects fabricated codes,
                                    |                                          gates memory_promote
                                 (MISS)                                                |
                                    v                                                  v
                             [3. Worker] -----------------------------------> Decision Trace + Verdict
                               (Flint)
                              KB search + 7-step solve
                              + SHA-256 artifact + memory
```

| Seat | Agent ID | Responsibility |
| --- | --- | --- |
| **Intake** (Fang) | `crew:fang-intake` | Queries KB playbook first; logs structured ticket artifact & memory. |
| **Cold Reader** (Fresh Session) | `crew:fresh-cold-reader` | Brand-new conversation, zero local cache; retrieves prior fix cold and verifies SHA-256. |
| **Worker** (Flint) | `crew:flint-worker` | Runs only on first-time tickets or misses; executes 7-step solve and writes canonical `verified_fix`. |
| **Final-Pass Auditor** (Bull Shark — our auditor) | `crew:bullshark-auditor` | Enforces author/auditor separation, checks Meko truth directly, rejects traps, gates `memory_promote`. |

---

## Slide 5 — All Six Meko Surfaces Verified (`run_03` Final Rehearsal: `all true`)

Both `run_02` and final rehearsal `run_03` (`SHIFT-2026-1226-FULL-03`, `EXIT=0`) assert all six rubric surfaces in `shift_receipt.json -> six_meko_surfaces`:

| # | Meko Surface | Tools Exercised | Measured `run_03` Final Rehearsal Receipt |
| ---: | --- | --- | --- |
| 1 | **Conversations** | `conversation_create`, `conversation_add_message`, `conversation_get` | Isolated per-seat conversations; auditor reads author trace owner-scoped. |
| 2 | **Memory** | `memory_add`, `memory_search`, `context_search`, `memory_get_all`, `memory_get_by_id` | Structured `[SHIFT-VERIFIED-FIX]` writes + cold reuse (`22/22` in `run_01`, `14/22` in `run_02`, `12/22` in `run_03`). |
| 3 | **Learning** | `memory_promote`, `selflearning_status`, `selflearning_shortfalls`, `selflearning_query_log`, `selflearning_verify` | **9** verified fixes promoted (`collective_memory_count: 9 -> 18`), **3** traps blocked; quality **78% -> 83%** (up from 62% pre-`run_02`), **3/3** verify replays OK. |
| 4 | **Knowledge** | `knowledgebase_upload_document`, `knowledgebase_document_status`, `knowledgebase_search` | Synthetic SOP playbook (9,515 B, **15 chunks**, idempotent `already_uploaded: true`); Intake **36/36** hits, Worker **24/24** hits. |
| 5 | **Artifacts** | `artifact_put`, `artifact_get` | Content-addressed canonical JSON; **15/15** auditor & reuse artifacts SHA-256 verified and read back. |
| 6 | **Decision Tracing** | `track_token_usage`, per-decision JSON traces + plain-English walkthrough | **111/111** `track_token_usage` OK (`109/109` in `run_02`, `101/101` in `run_01`); **15/15** Challenge 07 traces matched expected. |

---

## Slide 6 — Cold-Reuse Beat in Action (`FAM-01`, `CP-200`, Final Rehearsal `run_03`)

One agent solves a rush fulfillment lock; a brand-new session reuses the fix on a differently worded ticket.

| Stage | Ticket & Seat | Symptom Wording (Synthetic) | Effort (`run_03`) |
| --- | --- | --- | --- |
| **First-Time Solve** | `SUP-2026-4108` (`ORD-SYNTH-8842`) — Worker (`crew:flint-worker`) | *"Duplicate rush order ORD-SYNTH-8842 is stuck in PENDING_DISPATCH after a cancellation request; requires pre-cutoff warehouse hold..."* | **7 steps** · **1,147 tokens** · **8.41 s** · writes SHA-256 `118191fb...` + `CF-6125` |
| **Cold Reuse** | `SUP-2026-4112` (`ORD-SYNTH-8846`) — Cold Reader (`crew:fresh-cold-reader`) | *"We accidentally placed an expedited CP-200 probe kit order twice; clicking cancel in the web portal gave no error, yet the second order is still sitting queued..."* | **3 steps** · **511 tokens** · **5.05 s** · verifies `118191fb...` (`True`) -> `CF-6301` |

- **Zero shared local state:** Cold Reader starts a fresh conversation and pulls the fix strictly through Meko.
- **Single-pair impact (`run_03`):** **-57.1% steps**, **-55.4% tokens**, **-39.9% wall-clock time** — verified in `TRACE-05-SUP-2026-4112` (`VERIFIED_MATCH`).

---

## Slide 7 — First-Time vs Repeat Comparison (All Three Live Runs — Unfiltered)

36 synthetic tickets (**14 first-time**, **22 differently worded repeats**) measured directly by `crew/shift_runner.py` across all three runs:

| Metric | Run 01 (`FULL-01`) | Run 02 (`FULL-02`) | Run 03 (`FULL-03` — Final Rehearsal) |
| --- | --- | --- | --- |
| **Exit / Status** | Audit failures (fixed) | `EXIT=0` / `OK` | **`EXIT=0` / `OK`** |
| **Six Meko Surfaces Active** | 4/6 (before KB & Learning) | **6/6 (`all true`)** | **6/6 (`all true`)** |
| **Repeat Cold-Read Hit Rate** | **22/22 (100.0%)** | **14/22 (63.64%)** | **12/22 (54.55%)** *(see Slide 8)* |
| **Resolution Time (Mean: First -> Repeat)** | 6,583 -> 4,442 ms (**-32.52%**) | 8,202 -> 6,433 ms (**-21.56%**) | 10,065 -> 7,378 ms (**-26.70%**; med **-33.14%**) |
| **Total Tokens / Ticket (Mean: First -> Repeat)** | 931.1 -> 467.6 (**-49.79%**) | 1,054.9 -> 641.7 (**-39.17%**) | 1,058.9 -> 683.0 (**-35.50%**; med **-52.29%**) |
| **Crew Steps (Mean: First -> Repeat)** | 7.00 -> 3.00 (**-57.14%**) | 7.00 -> 4.45 (**-36.43%**) | 7.00 -> 4.82 (**-31.14%**; med **7.00 -> 3.00**) |
| **Meko MCP Tool Calls (Mean)** | 17.00 -> 10.18 (**-40.12%**) | 20.00 -> 14.45 (**-27.75%**) | 20.00 -> 15.32 (**-23.40%**; med 20 -> 13) |
| **Meko `track_token_usage` Logged** | 101/101 OK | 109/109 OK | **111/111 OK** |
| **Auditor Verdicts Matched Expected** | 5/15 (**10/15 inconclusive**) | **15/15 (12 verified, 3 rejected)** | **15/15 (12 verified, 3 rejected)** |
| **Learning Gate (`memory_promote`)** | Not yet wired | **9 promoted**, **3 blocked** | **9 promoted**, **3 blocked** |

---

## Slide 8 — Honest Quality Note: Cold-Read Hit Decline (First Reading — Superseded by Slides 8B–8C)

We publish all three runs unfiltered because real systems show real bottlenecks — never spun. This slide is the finding **as first reported**; the root-cause reading on it was then tested and **disproven** — see Slides 8B–8C:

- **Honest Quality Finding — Repeat Cold-Read Hits Declined Across Runs:**
  - **`run_01`: `22/22` (100.0%)** -> **`run_02`: `14/22` (63.64%)** -> **`run_03`: `12/22` (54.55%)**.
  - In `run_03`, **`FAM-02` (`BP-450`) dropped to `0/3`** (all three repeats missed and fell back to Worker, down from `2/3` in `run_02` and `3/3` in `run_01`).
  - Across promoted families `FAM-03`..`FAM-09`, **early repeats missed while later repeats hit** (`1/2` each); unpromoted trap families `FAM-01` (`3/3`) and `FAM-10` (`2/2`) hit 100%.
- **First Reading (Indexing / Retrieval Lag) — later disproven by the sealed experiment (Slide 8B):**
  - `memory_promote` moves approved fixes out of short-term memory into Collective Memories / Knowledge Base (`collective_memory_count: 0 -> 9 -> 18`, `knowledge_chunk_count: 15 -> 24 -> 33`).
  - Repeats arriving immediately after promotion — and as total datapack memories grew across repeated shifts (`memory_count: 148 -> 248 -> 329`) — experienced indexing and retrieval lag, falling back safely to Worker with zero bad closures.
- **What Fixed Cleanly (`run_01` -> `run_02`/`run_03`):**
  - Fixing the `memory_get_all` parser (`memories`/`data`) and adding the 4-layer Meko-verified auditor chain took audits from **5/15** (`10` inconclusive) to **15/15** in both `run_02` and `run_03`.

---

## Slide 8B — The Sealed Experiment: What Actually Caused the Decline

We sealed predictions **before** any run (2026-12-26, 13:03 EST) and ran four arms of the identical 36-ticket battery:

| Arm | Setup | Sealed Prediction | Result |
| --- | --- | --- | --- |
| **A** | Fresh datapack, unmodified code | ≥ 18/22 if growth is the cause | **14/22 — FAILED** |
| **B1** | Fresh datapack, shift-scoped queries | ≥ 18/22 | **14/22 — FAILED** |
| **B2** | Scoped, datapack grown by B1 | ≥ 16/22 if scoping defeats growth | **14/22 — FAILED** |
| **C** | Fresh datapack, 20 s settle + re-query | ≥ 18/22 if lag is the cause | **14/22 — FAILED** |

- **Every arm landed on exactly `14/22`** with the identical per-family fingerprint as `run_02`. Growth: **rejected**. Lag: **rejected**.
- **Receipt-proven mechanism:** the auditor's `memory_promote` gate **moves** each approved founder fix out of the memory bucket into the promoted Knowledge Base surface — and the cold path scored **0 hits from promoted surfaces in all 7 runs**. First repeat misses; its own never-promoted fallback record stays in memory; second repeat hits off the *first repeat*, not the founder.
- **The control case:** trap families `FAM-01`/`FAM-10` (promotion rejected, fixes never moved) hit from the founder directly in every run.
- **Confound disclosed:** `run_01`'s `22/22` ran pre-wiring code with **no promote gate at all** — the "decline" tracks the gate landing, not datapack growth. `FAM-02`'s `0/3` in `run_03` was variance (`2/3` in all four arms).

---

## Slide 8C — The Sealed Fix: Ask the Knowledge Base

One variable changed (`crew/shift_runner_kbfix.py`): after `context_search` + `memory_search` miss, the cold reader makes **one explicit `knowledgebase_search`** and runs the unchanged selector over its rows. Predictions sealed 14:15 EST, before the runs:

| Prediction | Result |
| --- | --- |
| **F1** (fresh datapack): hits **≥ 19/22** (baseline 14/22) | **`22/22` (100%) — PASS** |
| Promoted-surface hits **> 0** (0 in all 7 prior runs) | **17 — PASS** |
| First repeats sourced from the founder: **≥ 6 of 8** families | **10 of 10 — PASS, exceeded** |
| Trap families unchanged (`3/3`, `2/2`, from memory) | **PASS** |
| Auditor **15/15**; repeats beat first-time on tokens/steps | **PASS** (both runs) |
| **F2** (grown datapack): **≥ 18/22**, no collapse | **`22/22` (100%) — PASS** |

- **Efficiency with the fix:** repeats now save **-53.93% tokens** (F1) / **-54.10%** (F2) and **-57.14% steps** in both runs — every repeat on the 3-step cold-reuse path.
- **Structural bonus:** no shadow copies — every non-trap repeat resolves from the **single audited, promoted founder record**, which is the design's claim, now actually true of the cold path.
- **Documented, deliberately unfixed:** the tertiary fallback `memory_get_all(promoted=True)` returns rows under a `promoted_memories` key the collector never reads (0 rows) — recorded for a separate sealed repair; moot for the cold path.
- **Lesson that generalizes:** if a promote gate moves records across surfaces, every read path must be re-pointed at the destination surface explicitly. A fallback that "also checks promoted" is not evidence it can see them.

---

## Slide 9 — Decision-Trace Story: The `CF-7125` Kill (Challenge 07)

How a non-technical reader inspects a rejected claim in under 2 minutes (`run_03`, `TRACE-01-SUP-2026-4108`):

1. **Canonical Record Stored:** Worker resolves `SUP-2026-4108` (`ORD-SYNTH-8842`, `CP-200`) with official code **`CF-6125`** and SHA-256 artifact `118191fb...`.
2. **Fabricated Claim Submitted:** Closure claim asserts **`CF-7125`** — one digit off, nonexistent in the record.
3. **Independent Final-Pass Audit (`crew:bullshark-auditor`, our auditor):**
   - Separation check: `crew:bullshark-auditor` not in `['crew:fang-intake', 'crew:flint-worker']` (`passed: true`).
   - Primary-source check: pulls Meko record + verifies artifact SHA-256 (`true`) + checks author conversation (`readable: true`).
4. **Verdict Sealed & Promotion Blocked:**
   - Verdict: **`REJECTED_FABRICATED_CONFIRMATION_CODE`** (`CF-7125` != `CF-6125`).
   - Gate: **`BLOCKED_BY_AUDITOR_VERDICT`** (`memory_promote` never called).
   - Permanent verdict artifact `6a26f606...` written to Meko and read back byte-for-byte (`true`).

**All 3 planted traps caught in both `run_02` and `run_03`:** `SUP-2026-4108` (`CF-7125` vs `CF-6125`), `SUP-2026-4119` (`CF-9311` vs `CF-6311`), `SUP-2026-4125` (`CF-8266` vs `CF-6266`).

---

## Slide 10 — Human-in-the-Loop Gate (`memory_promote`)

Challenge 02 encourages a human-in-the-loop gate where **only approved fixes enter durable memory**:

```text
  Worker Candidate Fix (unpromoted)
           │
           ▼
  Final-Pass Auditor (crew:bullshark-auditor — our auditor)
           ├── VERIFIED_MATCH (new fix)  --> memory_promote() --> Collective Memories (9 promoted / shift)
           ├── VERIFIED_MATCH (repeat)   --> Already governed (no duplicate promotion: 3 repeats)
           └── REJECTED / INCONCLUSIVE   --> BLOCKED_BY_AUDITOR_VERDICT (3 traps blocked / shift)
```

- **Live `run_03` Final Rehearsal Learning Proof:**
  - `collective_memory_count`: **`9 -> 18`** | `shared_knowledge_count`: **`10 -> 19`** | `knowledge_chunk_count`: **`24 -> 33`**
  - `selflearning_status` retrieval quality: **`78% -> 83%`** (`avg_score: 0.7844 -> 0.8047`, `0` zero-result searches; up from `62%` pre-`run_02`)
  - `selflearning_verify` query replays: **`3/3 OK`**
- **Interactive Human Sign-Off Mode:** Run `crew/shift_runner.py --skip-promote` to hold verified fixes in candidate state while a human supervisor reviews `auditor_traces_summary.md` and approves promotion explicitly.

---

## Slide 11 — Run the Shift Yourself (One Command)

Zero Node.js required (Python 3.12+ and `requests`). Works live against Meko or locally offline:

**1. Live 36-Ticket Shift Against Your Meko Datapack**
```bash
python crew/shift_runner.py --key-file keys/meko.key --datapack-id <YOUR_MEKO_DATAPACK_ID> --shift-id auto --out-dir shift_runs/local_run
```
- Idempotently uploads & indexes `crew/fixtures/support_playbook_synthetic.md` into your Knowledge Base.
- Runs all 36 synthetic tickets through Intake, Cold Reader, Worker, and Final-Pass Auditor.
- Generates `comparison_table.md`, `auditor_traces_summary.md`, `shift_receipt.json`, `selflearning_receipt.json`, and all 15 JSON decision traces automatically.

**2. Full Offline Loopback Verification (Zero API Key Required)**
```bash
python crew/test_shift_runner_offline.py
```

---

## Slide 12 — Summary & Deliverables

**Shared Shift** delivers every Challenge 02 outcome plus sibling Challenge 07 & 08 evidence, verified through final rehearsal **`run_03`**:

- **36 synthetic tickets** (14 first-time, 22 differently worded repeats) + synthetic KB SOP playbook (`15` chunks).
- **All 6 Meko surfaces verified `true`** (`conversations`, `memory`, `learning`, `knowledge`, `artifacts`, `decision tracing`).
- **Final rehearsal `run_03` measured reductions (produced by the run, `track_token_usage` `111/111 OK`):** time **-26.70%**, tokens **-35.50%** (median **-52.29%**), steps **-31.14%** (median **7 -> 3**); **15/15 audits**, **9 promoted**, **3/3 traps blocked**.
- **Transparent quality reporting:** all three runs published side-by-side (`run_01` 22/22 -> `run_02` 14/22 -> `run_03` 12/22 cold-read hits) — and the chapter after them: a sealed experiment that rejected our own first explanation (growth/lag), a receipt-proven promote-gate mechanism, and a sealed fix that restored **22/22 in fresh (F1) and grown (F2) datapacks** with **17 promoted-surface hits** (`docs/experiment-and-fix.md`).
- **Clear decision-trace story & reproducible prototype:** 15 tamper-evident JSON traces + 2-minute walkthrough (`docs/explain-this-decision.md`) + one-command runner (`MIT License`, 100% synthetic data).
