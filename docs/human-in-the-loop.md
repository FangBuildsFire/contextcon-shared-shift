# Human-in-the-Loop & Auditor Approval Gate

Challenge 02 encourages **"a human-in-the-loop step where only approved fixes are saved to memory."** In **Shared Shift**, our independent final-pass auditor gate implements that exact approval boundary mechanically against Meko's `memory_promote` surface — and produces a 2-minute human-readable evidence packet for every decision.

---

## 1. Why an Approval Gate Matters

Shared memory amplifies whatever enters it:

- If a **verified fix** enters Collective Memories, every future agent session solves repeat tickets faster and with fewer tokens.
- If a **fabricated or unverified closure** enters Collective Memories, every future agent inherits the error with high confidence.

Shared Shift refuses to treat "an agent wrote a reply" as "this is now collective truth." Instead, newly solved fixes live as **candidate shift memories** until they pass an independent verification gate.

---

## 2. How the Gate Works in Meko

```text
  Worker (crew:flint-worker)
       │  Writes candidate [SHIFT-VERIFIED-FIX] + canonical SHA-256 artifact
       ▼
  Candidate Shift Memory (unpromoted)
       │
       ▼
  Final-Pass Auditor (crew:bullshark-auditor — Bull Shark verification pass, our auditor)
       │  1. Enforces separation: auditor_agent_id NOT IN author_agent_ids
       │  2. Pulls ground truth directly from Meko (never trusts local claim)
       │  3. Verifies canonical JSON artifact SHA-256 + owner conversation trace
       │  4. Compares claimed confirmation code against stored ground truth
       │
       ├── VERIFIED_MATCH (first-time candidate fix)
       │        └──> Calls Meko memory_promote(conversation_id, memory_ids, ...)
       │             -> Promoted to Collective Memories & Shared Knowledge
       │             -> learning_gate.decision = APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY
       │
       ├── VERIFIED_MATCH (repeat reuse of an already-governed fix)
       │        └──> No duplicate promotion required
       │             -> learning_gate.decision = APPROVED_REUSE_ALREADY_GOVERNED
       │
       └── REJECTED_FABRICATED_CONFIRMATION_CODE (or INCONCLUSIVE)
                └──> Promotion strictly BLOCKED (memory_promote never called)
                     -> Rejection permanently written to decision trace & Meko
                     -> learning_gate.decision = BLOCKED_BY_AUDITOR_VERDICT
```

---

## 3. Live Gate Receipts (`run_02`: `SHIFT-2026-1226-FULL-02`)

Every promotion and every block in `run_02` is verified by live Meko receipts (`shift_runs/run_02/shift_receipt.json` and `selflearning_receipt.json`):

| Gate Outcome | Count | Tickets | Meko State Change |
| --- | ---: | --- | --- |
| **`APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY`** | **9** | `SUP-2026-4109`, `4110`, `4111`, `4113`, `4115`, `4116`, `4118`, `4120`, `4122` | `memory_promote` inserted 9 memories: `collective_memory_count: 0 -> 9`, `knowledge_chunk_count: 15 -> 24`, `shared_knowledge_count: 1 -> 10`. |
| **`BLOCKED_BY_AUDITOR_VERDICT`** | **3** | `SUP-2026-4108` (`CF-7125` vs `CF-6125`), `SUP-2026-4119` (`CF-9311` vs `CF-6311`), `SUP-2026-4125` (`CF-8266` vs `CF-6266`) | `memory_promote` **not called**; `0` fabricated claims promoted; rejection verdicts persisted and read back (`True`). |
| **`APPROVED_REUSE_ALREADY_GOVERNED`** | **3** | `SUP-2026-4112`, `4130`, `4137` | Verified cold-read applications of already-governed fixes; no duplicate promotion created. |

Post-shift self-learning verification (`selflearning_status` + `selflearning_verify`) confirmed the datapack's measured retrieval quality rose from **62%** (`avg_score: 0.7297`, `33/53` high-band) before the shift to **78%** (`avg_score: 0.7834`, `80/103` high-band, `0` zero-result searches) after the shift, with `3/3` `selflearning_verify` query replays completing cleanly.

---

## 4. Plugging Directly Into Human Sign-Off

The same boundary supports both automated gating during batch shifts and interactive human sign-off in production support teams:

1. **Pre-packed review packet.** Every audited ticket emits a self-contained JSON decision trace (`traces/trace_*.json`) and a plain-English explanation in `auditor_traces_summary.md` showing claimed code, stored code, SHA-256 verification status, and separation check.
2. **Explicit opt-in promotion.** Running `crew/shift_runner.py --skip-promote` (or standalone `crew/auditor.py` without `--promote-on-approve`) holds all verified fixes in candidate state until a human supervisor reviews `auditor_traces_summary.md` and approves promotion via `memory_promote`.
3. **Fail-closed default.** If Meko ground truth is missing (`VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING`), if SHA-256 verification fails, or if the auditor matches an author seat, the gate fails closed and blocks promotion.

Nothing enters collective memory on trust alone — only on a verified, inspectable record.
