# Shared Shift — Architecture & Crew Design

This document describes the four-seat support crew, how the crew operates across all **six Meko surfaces**, how the architecture implements **inter-chat continuity** without prompt stuffing, and the engineering lessons measured across live runs `run_01` and `run_02`.

---

## 1. Design Principles

1. **Bounded seats, zero self-grading.** The agent that writes a fix never audits its own claim. Every closure audit checks `auditor_agent_id not in author_agent_ids` and records the result in the decision trace.
2. **Cold reuse over shared state.** The Cold Reader starts a fresh Meko conversation with zero local files or prior chat history. If Meko does not return a matching, SHA-256-verifiable fix, the Cold Reader fails over honestly to the Worker instead of guessing.
3. **Retrieval over context stuffing (the retrieval paradox).** Rather than dumping full shift transcripts into every ticket turn, each seat queries Meko for only the relevant playbook chunk and matching prior fix, keeping per-ticket token usage compact and measurable.
4. **Evidence-backed promotion.** An unverified fix stays out of Collective Memories. Only fixes that pass the independent final-pass auditor are promoted via `memory_promote`.
5. **Zero-Node, reproducible transport.** All crew scripts use a minimal Python 3.12 + `requests` client (`crew/meko_client.py`) speaking MCP Streamable HTTP (`2025-03-26`), with API keys read strictly from `--key-file` and secret redaction enforced on every saved receipt.

---

## 2. The Four Crew Seats

```text
                      Dedicated Meko Datapack (contextcon-shared-shift-2026)
              [ Knowledge Base | Shared Memory | Collective Memories | Artifacts | Conversations | Traces ]
                        ^                ^                 ^                       ^
                        |                |                 |                       |
   Ticket -----> [1. Intake] -----> [2. Cold Reader] -----> (HIT: 3 steps, SHA-256 verified) ----+
                  (Fang)             (Fresh Session)                                              |
                 KB search           Zero prior chat                                              v
                 + log ticket        context_search                                     [4. Final-Pass Auditor]
                                           |                                            (Bull Shark — our auditor)
                                        (MISS)                                          Cross-checks Meko truth,
                                           v                                            rejects fabricated codes,
                                    [3. Worker]                                         promotes ONLY approved fixes
                                     (Flint)                                            via memory_promote
                                    KB search + 7-step solve                                      |
                                    + SHA-256 artifact + memory                                   v
                                           +--------------------------------------------> Decision Trace + Verdict
```

### Seat 1 — Intake (`crew:fang-intake`, seat: Fang)
- **Script:** `crew/intake.py` (standalone Beat 1A) and `_run_intake_turn` inside `crew/shift_runner.py`.
- **Job:** Searches the Meko Knowledge Base playbook (`knowledgebase_search`) for the ticket's category and SKU before routing, creates an isolated ticket conversation, stores the canonical intake JSON artifact (`artifact_put`), logs the intake message (`conversation_add_message`), and writes a structured intake memory (`memory_add`).

### Seat 2 — Cold Reader (`crew:fresh-cold-reader`, seat: Fresh Session)
- **Script:** `crew/cold_reader.py` (standalone Beat 2) and `_run_cold_reader_turn` inside `crew/shift_runner.py`.
- **Job:** Opens a brand-new conversation with no local cache and no prior transcript. Searches Meko cold (`context_search` with `include_kb=True`, plus `memory_search` and promoted-memory fallback), locates a matching `[SHIFT-VERIFIED-FIX]` for the same issue family/SKU within the active shift scope, fetches the worker's canonical JSON artifact via `artifact_get`, verifies its SHA-256 byte-for-byte, and applies the learned fix to the new (differently worded) repeat ticket in **3 steps**. On a genuine miss, it hands off cleanly to the Worker.

### Seat 3 — Worker (`crew:flint-worker`, seat: Flint)
- **Script:** `crew/worker.py` (standalone Beat 1B) and `_run_worker_turn` inside `crew/shift_runner.py`.
- **Job:** Runs on first-time tickets (and on any cold-read miss fallback). Searches the Knowledge Base SOP (`knowledgebase_search`), executes the full **7-step** diagnostic and remediation workflow, writes a canonical JSON `verified_fix` artifact (`artifact_put`), logs the conversation trace (`conversation_add_message`), writes the structured `[SHIFT-VERIFIED-FIX]` record to shared memory (`memory_add`), and confirms persistence.

### Seat 4 — Final-Pass Auditor (`crew:bullshark-auditor`, seat: Bull Shark verification pass — our auditor)
- **Script:** `crew/auditor.py` (standalone Beat 3) and `_run_auditor_pass` inside `crew/shift_runner.py`.
- **Job:** Runs as the final verification pass on audited tickets (15 across the 36-ticket shift, including 3 planted fabricated-code traps). Enforces independent-auditor separation (`crew:bullshark-auditor` vs authors), retrieves ground truth directly from Meko via a four-layer chain (never trusting local fixture values), verifies canonical artifact SHA-256 and owner conversation readability, issues `VERIFIED_MATCH` or `REJECTED_FABRICATED_CONFIRMATION_CODE`, gates `memory_promote`, persists the verdict across all Meko surfaces, verifies byte-exact artifact readback, and writes a Challenge 07 decision trace JSON.

---

## 3. Mapping All Six Meko Surfaces

The contest rubric names six Meko surfaces: **conversations, memory, learning, knowledge, artifacts, and decision tracing**. Shared Shift exercises all six in every `run_02`-class shift and asserts every boolean flag in `shift_receipt.json -> six_meko_surfaces`:

1. **Conversations:** Per-seat `conversation_create` + `conversation_add_message` + auditor owner-scoped `conversation_get(..., include_messages=True)`.
2. **Memory:** `memory_add` for intake, worker fixes, cold-read applications, and verdicts; `memory_search`, `context_search`, `memory_get_all`, and `memory_get_by_id` for cross-agent retrieval and ground-truth verification.
3. **Learning:** Auditor-gated `memory_promote` promotes approved `verified_fix` memories into Collective Memories (`0 -> 9` in `run_02`), while pre-shift and post-shift closeout calls `selflearning_status`, `selflearning_shortfalls`, `selflearning_query_log`, and `selflearning_verify` (up to 3 query replays) and records `selflearning_receipt.json`.
4. **Knowledge:** `crew/setup_knowledgebase.py` uploads `crew/fixtures/support_playbook_synthetic.md` (9,515 bytes, SHA-256 `baab7a5eaf71ebe61ca63023659a03061ed70f1f63b90147a73ae0f84ef858f7`) via `knowledgebase_upload_document` + presigned S3 multipart POST (strictly zero Meko authorization header sent to S3) + `knowledgebase_document_status` polling until `completed` (15 chunks). Both Intake and Worker call `knowledgebase_search` before solving.
5. **Artifacts:** Every ticket intake, worker fix, cold-read application, and auditor verdict is canonicalized as sorted UTF-8 JSON, hashed with SHA-256 locally, uploaded with `artifact_put`, and verified via `artifact_get` on reuse and audit.
6. **Decision Tracing:** Every ticket turn logs deterministic serialized token counts to Meko via `track_token_usage` (`109/109 OK` in `run_02`), and each of the 15 audited decisions emits a structured JSON trace under `traces/trace_01_*.json .. trace_15_*.json` plus `auditor_traces_summary.md`.

---

## 4. Inter-Chat Continuity Architecture

Shared Shift mirrors a live inter-chat continuity pattern already used by real household agents operating across stateless sessions:

- **Shared durable registry:** Every resolved fix is written once with stable identifiers (`shift_id`, `issue_family`, `category`, `SKU`, `artifact_hash`, `confirmation_code`).
- **Retrieval gate before solving:** Incoming work always checks the Knowledge Base SOP and shared memory before opening a full diagnostic investigation.
- **Verification before promotion:** New findings only graduate from short-term shift memory into Collective Memories after an independent pass confirms the artifact and trace match the claim.

This turns isolated chats into a compounding crew where agents build on each other's verified learning while preserving a complete audit trail.

---

## 5. Engineering Retrospective: `run_01` -> `run_02`

### Run 01 Diagnosis (`SHIFT-2026-1226-FULL-01`)
Run 01 hit **22/22 (100.0%)** repeat cold-reads with **-49.79% tokens** and **-57.14% steps**, but the auditor returned `VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING` on **10/15** audited tickets. Two root causes were found in the live receipts:
1. **Live Meko schema mismatch in fallback parser:** Live Meko 3.2.4 `memory_get_all` returns `{"memories": [{"id", "data", ...}]}` rather than `{"results": [{"memory", ...}]}`, causing the fallback to parse zero rows whenever semantic search missed.
2. **Unscoped semantic recall competition:** Auditor queries lacked `run_id` scoping and shared boilerplate terms across rows, pushing freshly written hardware-jargon fixes below the top-15 cutoff.

### Fixes Shipped for Run 02 (`SHIFT-2026-1226-FULL-02`)
1. **Four-layer Meko-verified auditor chain:**
   - Layer 1: `memory_search` scoped by `run_id=author_conversation_id` + `context_search(include_kb=True)`.
   - Layer 2: Normalized `memory_get_all` (`memories`/`data` + `results`/`memory`) + `memory_get_by_id` with bounded indexing-lag retry (`0.75s`).
   - Layer 3: Direct tamper-evident `artifact_get(content_hash=...)` with byte-exact SHA-256 check.
   - Layer 4: Owner-scoped `conversation_get(..., include_messages=True)` trace verification.
   - Result: **15/15 auditor verdicts matched expected** (12 `VERIFIED_MATCH`, 3 `REJECTED_FABRICATED_CONFIRMATION_CODE`).
2. **Knowledge Base & Learning wiring (all 6 surfaces `true`):**
   - Uploaded `support_playbook_synthetic.md` (15 chunks) and wired `knowledgebase_search` into Intake (`36/36` hits) and Worker (`22/22` hits).
   - Wired `memory_promote` into the auditor approval gate (`9` promoted, `3` traps blocked) and `selflearning_*` closeout (`quality: 62% -> 78%`, `3/3` verify replays OK).
3. **Observed post-promotion indexing lag in `run_02` (14/22 repeat hits):**
   - Because `memory_promote` moves an approved fix out of active short-term memory into Collective Memories / Knowledge Base, the earliest repeat arriving seconds after founder promotion missed before KB vector indexing caught up (`8` early misses across the `8` promoted families `FAM-02`..`FAM-09`).
   - Those `8` tickets fell back safely to the Worker without data loss, while **all later repeats in those families — and all `5/5` repeats in unpromoted trap families `FAM-01` and `FAM-10` — hit cleanly (`14/22 = 63.64%`)**.
   - Even including all `8` fallback repeats, `run_02` delivered **-21.56% mean time**, **-39.17% mean tokens**, and **-36.43% mean steps** (with **repeat medians** at **3.00 steps** and **494.5 tokens** vs 7.00 steps and 1,056.5 tokens first-time).
