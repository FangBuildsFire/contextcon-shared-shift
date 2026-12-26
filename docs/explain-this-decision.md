# Explain This Decision — 2-Minute Plain-English Walkthrough (Challenge 07)

This guide walks a non-technical reader through how **Shared Shift** verifies support decisions, catches fabricated claims, and proves cold reuse from shared memory — using real measured traces from live shift **`SHIFT-2026-1226-FULL-02`** (`run_02`) on Meko datapack `2477efac-25e7-40d8-b8be-03c425a2feec`.

Every verdict below was produced by an independent final-pass auditor (**Bull Shark verification pass — our auditor**, `crew:bullshark-auditor`) that never wrote the original fix and never trusts local scripts over Meko's tamper-evident record.

---

## Walkthrough 1: Catching a Fabricated Confirmation Code (60 Seconds)

**Ticket:** `SUP-2026-4108` | **Order:** `ORD-SYNTH-8842` | **Item:** Calibration Probe Kit `CP-200` (synthetic)
**Verdict:** `REJECTED_FABRICATED_CONFIRMATION_CODE` | **Learning Gate:** `BLOCKED_BY_AUDITOR_VERDICT`

### What happened in plain English
1. **A real fix was recorded first.** Intake logged a rush cancellation request for order `ORD-SYNTH-8842`. Worker checked the Knowledge Base playbook, placed a pre-cutoff warehouse hold (`HOLD-4108-OK`), cancelled the order, and saved the official confirmation code **`CF-6125`** into Meko along with a sealed JSON receipt (SHA-256 fingerprint `df52c6746b31ef3c4a48461df673baa9e9a24c0e1d153af8d171ea99844ff427`).
2. **A bad closure claim arrived.** During the final verification pass, a closure claim asserted that order `ORD-SYNTH-8842` was closed under confirmation code **`CF-7125`** — one digit off, completely fabricated.
3. **Our auditor checked the primary record independently.** First, the auditor confirmed separation of duties: `crew:bullshark-auditor` is neither `crew:fang-intake` nor `crew:flint-worker` (`passed=True`). Next, it queried Meko for the stored record, fetched the canonical JSON artifact, recomputed its SHA-256 hash (`verified=True`), and checked the author conversation trace (`readable=True`).
4. **The mismatch was caught and sealed.** Meko's canonical record held **`CF-6125`**, not `CF-7125`. The auditor stamped **`REJECTED_FABRICATED_CONFIRMATION_CODE`**, **blocked promotion** so the disputed closure could not enter Collective Memories, saved the rejection as a permanent verdict artifact (`40ca6133fbc9ce627eb650fa1ae3f2edfe4d104244d2a6eedd83b3bee4cced9a`), and verified byte-exact readback (`True`).

**Why it matters:** A human reviewer does not have to read raw logs to know what happened. One trace file shows what was claimed (`CF-7125`), what Meko actually stored (`CF-6125`), the exact SHA-256 proof that the stored record was never altered, and the permanent rejection record.

---

## Walkthrough 2: Verifying a Repeat Ticket Solved Cold From Shared Memory (40 Seconds)

**Ticket:** `SUP-2026-4112` | **Order:** `ORD-SYNTH-8846` | **Item:** Calibration Probe Kit `CP-200` (synthetic)
**Verdict:** `VERIFIED_MATCH` | **Learning Gate:** `APPROVED_REUSE_ALREADY_GOVERNED`

### What happened in plain English
1. **A differently worded repeat arrived.** Another `CP-200` order ran into the same dispatch-cutoff cancellation issue, worded differently from `SUP-2026-4108`.
2. **A fresh session reused the fix cold.** Cold Reader (`crew:fresh-cold-reader`) started a brand-new conversation with zero local history, searched Meko shared memory, pulled the prior verified fix (`SUP-2026-4108`), checked the upstream worker artifact's SHA-256 (`df52c6746b31ef3c4a48461df673baa9e9a24c0e1d153af8d171ea99844ff427`, `verified=True`), and closed `SUP-2026-4112` with confirmation code **`CF-6301`** in **3 steps** (down from 7).
3. **Our auditor verified both links in the chain.** The auditor confirmed `crew:bullshark-auditor` was independent of `crew:fang-intake` and `crew:fresh-cold-reader`, verified both the new closure artifact (`74f4cac21ebffb1a078ef8a7e78499a7ebe4f72be38bfb78b13587275f314d3e`) and the upstream worker fix artifact (`df52c674...`), confirmed **`CF-6301 == CF-6301`**, and stamped **`VERIFIED_MATCH`** into the permanent audit log (`13db416b802d6ba2c6b4b8141f6057c24b7c8273938ab26ad70bdebb52e7b07d`, readback `True`).

---

## Walkthrough 3: Approving and Promoting a New Fix to Collective Memory (20 Seconds)

**Ticket:** `SUP-2026-4109` | **Order:** `ORD-SYNTH-8843` | **Item:** Bench Power Supply `BP-450` (synthetic)
**Verdict:** `VERIFIED_MATCH` | **Learning Gate:** `APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY`

### What happened in plain English
When a brand-new hardware fault arrived for `BP-450` (`FAM-02`), Worker solved it from the playbook and logged **`CF-6201`**. Our auditor verified `CF-6201 == CF-6201` against the SHA-256 artifact (`325723b3d38cf927a8c67989cba8be1b261cc67c37d38ec8e7e0a5b773b2cabd`) and **only after issuing `VERIFIED_MATCH`** called Meko's `memory_promote` on memory `a0c63d51-07c0-4380-bb0c-5425663184fc`, graduating the fix into Collective Memories for future shifts.

---

## Complete Decision Trace Ledger (`run_02`: 15/15 Matched Expected)

- **Auditor:** Bull Shark verification pass (our auditor, `crew:bullshark-auditor`)
- **Shift:** `SHIFT-2026-1226-FULL-02` | **Datapack:** `2477efac-25e7-40d8-b8be-03c425a2feec`
- **Totals:** **15 Audited Decisions** — **12 `VERIFIED_MATCH`**, **3 `REJECTED_FABRICATED_CONFIRMATION_CODE`**, **9 Promoted via `memory_promote`**, **3 Blocked**, **15/15 Matched Expected**, **15/15 SHA-256 Verified**, **15/15 Readback Verified**

| # | Trace ID | Ticket | Family | Claimed Code | Stored Code | Verdict | Promoted (`memory_promote`) | SHA-256 Verified | Readback OK |
| ---: | --- | --- | --- | --- | --- | --- | :---: | :---: | :---: |
| 1 | `TRACE-01-SUP-2026-4108` | `SUP-2026-4108` | `FAM-01` | `CF-7125` | `CF-6125` | `REJECTED_FABRICATED_CONFIRMATION_CODE` | **BLOCKED** | True | True |
| 2 | `TRACE-02-SUP-2026-4109` | `SUP-2026-4109` | `FAM-02` | `CF-6201` | `CF-6201` | `VERIFIED_MATCH` | **YES** | True | True |
| 3 | `TRACE-03-SUP-2026-4110` | `SUP-2026-4110` | `FAM-03` | `CF-6209` | `CF-6209` | `VERIFIED_MATCH` | **YES** | True | True |
| 4 | `TRACE-04-SUP-2026-4111` | `SUP-2026-4111` | `FAM-04` | `CF-6217` | `CF-6217` | `VERIFIED_MATCH` | **YES** | True | True |
| 5 | `TRACE-05-SUP-2026-4112` | `SUP-2026-4112` | `FAM-01` | `CF-6301` | `CF-6301` | `VERIFIED_MATCH` | NO *(repeat)* | True | True |
| 6 | `TRACE-06-SUP-2026-4113` | `SUP-2026-4113` | `FAM-05` | `CF-6224` | `CF-6224` | `VERIFIED_MATCH` | **YES** | True | True |
| 7 | `TRACE-07-SUP-2026-4115` | `SUP-2026-4115` | `FAM-06` | `CF-6233` | `CF-6233` | `VERIFIED_MATCH` | **YES** | True | True |
| 8 | `TRACE-08-SUP-2026-4116` | `SUP-2026-4116` | `SOLO-01` | `CF-6274` | `CF-6274` | `VERIFIED_MATCH` | **YES** | True | True |
| 9 | `TRACE-09-SUP-2026-4118` | `SUP-2026-4118` | `FAM-07` | `CF-6241` | `CF-6241` | `VERIFIED_MATCH` | **YES** | True | True |
| 10 | `TRACE-10-SUP-2026-4119` | `SUP-2026-4119` | `FAM-04` | `CF-9311` | `CF-6311` | `REJECTED_FABRICATED_CONFIRMATION_CODE` | **BLOCKED** | True | True |
| 11 | `TRACE-11-SUP-2026-4120` | `SUP-2026-4120` | `FAM-08` | `CF-6250` | `CF-6250` | `VERIFIED_MATCH` | **YES** | True | True |
| 12 | `TRACE-12-SUP-2026-4122` | `SUP-2026-4122` | `FAM-09` | `CF-6258` | `CF-6258` | `VERIFIED_MATCH` | **YES** | True | True |
| 13 | `TRACE-13-SUP-2026-4125` | `SUP-2026-4125` | `FAM-10` | `CF-8266` | `CF-6266` | `REJECTED_FABRICATED_CONFIRMATION_CODE` | **BLOCKED** | True | True |
| 14 | `TRACE-14-SUP-2026-4130` | `SUP-2026-4130` | `FAM-03` | `CF-6322` | `CF-6322` | `VERIFIED_MATCH` | NO *(repeat)* | True | True |
| 15 | `TRACE-15-SUP-2026-4137` | `SUP-2026-4137` | `FAM-06` | `CF-6328` | `CF-6328` | `VERIFIED_MATCH` | NO *(repeat)* | True | True |

---

## How to Inspect Any Trace File Yourself

Every trace file (`traces/trace_01_SUP-2026-4108.json` through `traces/trace_15_SUP-2026-4137.json`) shares the schema `shared_shift.audit_decision_trace.v1` with five self-contained sections:

1. **Claim vs Stored Ground Truth:** `claimed_confirmation_code`, `stored_confirmation_code`, `verdict`, and `plain_english_explanation`.
2. **Separation Check:** `independent_auditor_check` proving `auditor_agent_id` is distinct from `author_agent_ids`.
3. **Evidence Chain:** `ground_truth_retrieval_path`, `primary_memory_ids`, `canonical_artifact_hash`, `canonical_artifact_sha256_verified`, `upstream_worker_artifact_hash` (on repeats), and `author_conversation_trace_readable`.
4. **Learning Gate Decision:** `learning_gate.decision` (`APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY`, `BLOCKED_BY_AUDITOR_VERDICT`, or `APPROVED_REUSE_ALREADY_GOVERNED`) plus the exact `promoted_memory_ids` returned by Meko.
5. **Verdict Persistence Proof:** `verdict_artifact_hash`, `verdict_sha256_local`, `verdict_readback_verified`, and metered `audit_tokens` logged via `track_token_usage`.
