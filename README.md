# Shared Shift

**Never solve the same support ticket twice — and never close a ticket on an unverified claim.**

**Shared Shift** is a multi-agent support crew built on [Meko](https://mekodata.ai) for **ContextCon: Remember Everything** (**Challenge 02 — Agentic Support**, competing contest-wide for **Best Use of Shared Memory**). A bounded four-seat crew — Intake, Worker, Cold Reader, and an independent Final-Pass Auditor — processes a 36-ticket synthetic support shift against one dedicated Meko datapack (`contextcon-shared-shift-2026`), proves cross-agent cold reuse across fresh sessions, verifies every audited claim against tamper-evident Meko artifacts, and promotes only auditor-approved fixes into Collective Memories.

---

## The Problem

Support operations hit two failure modes at the same time:

1. **Amnesia across sessions.** One agent investigates a hardware fault or fulfillment cutoff, finds the fix, and closes the ticket. Ten minutes later, a differently worded ticket for the same root cause arrives in a brand-new session with zero shared history — and the second agent burns tokens, tool calls, and wall-clock time solving it from scratch.
2. **The retrieval paradox and silent fabrication.** Stuffing raw ticket history into every prompt degrades answer quality and drives token volume up, while unverified memory writes let a single hallucinated confirmation code (for example, claiming `CF-7125` when the canonical record holds `CF-6125`) poison every future shift.

**Shared Shift** addresses both with one architecture: **agents that build on each other's learning, backed by a clear, tamper-evident decision trace story.** Instead of passing full transcripts around, each crew seat reads only the relevant slice from Meko's shared knowledge base and memory, cross-checks the canonical SHA-256 artifact, and submits closure claims to an independent final-pass auditor before any new fix is promoted to durable collective memory.

---

## Inter-Chat Continuity: Pattern Proven in Daily Use

This architecture is not a synthetic toy bolted together for a demo. The underlying inter-chat continuity pattern — a shared durable registry paired with a cold retrieval gate and independent verification — is the same pattern that already runs a real household's working agents across fresh, stateless sessions.

In practice, every agent session starts cold. Continuity only holds when:

- **Learnings live outside any single chat window**, structured so a fresh session can retrieve and verify them without sharing local files or conversation history.
- **Agents build on each other's verified work**, pulling the relevant playbook SOP and prior fix slice rather than replaying full transcripts.
- **A clear decision trace separates real records from plausible guesses**, so an independent reader can inspect why a ticket was closed, rejected, or promoted in two minutes.

Shared Shift packages that continuity pattern into a reproducible, 100% synthetic support shift with machine-generated receipts across all six Meko surfaces.

---

## Crew Design

Four distinct agent seats share one dedicated Meko datapack. No seat grades its own work.

| Seat | Agent ID | Role in the Shift |
| --- | --- | --- |
| **Intake** (Fang) | `crew:fang-intake` | Triages each incoming ticket, searches the Meko Knowledge Base playbook first, and logs the structured ticket record across Meko surfaces. |
| **Worker** (Flint) | `crew:flint-worker` | Runs only when Cold Reader finds no verified match in shared memory. Consults the Knowledge Base SOP, executes the full multi-step diagnostic resolution, and publishes a canonical SHA-256 `verified_fix` artifact + shared memory record. |
| **Cold Reader** (Fresh Session) | `crew:fresh-cold-reader` | Starts in a brand-new conversation with zero local cache and zero prior chat history. Queries Meko shared memory cold, retrieves the prior fix, cross-verifies the canonical worker artifact's SHA-256 via `artifact_get`, and applies the fix to differently worded repeat tickets in 3 steps. |
| **Final-Pass Auditor** (Bull Shark — our auditor) | `crew:bullshark-auditor` | Runs as the final verification pass on audited tickets. Enforces strict author/auditor separation, checks closure claims directly against stored Meko memories, SHA-256 artifacts, and owner-scoped conversation traces, rejects fabricated confirmation codes, and gates `memory_promote` so only approved fixes enter Collective Memories. |

See [docs/architecture.md](docs/architecture.md) for the full crew sequence, three-beat design, and failure-handling mechanics.

---

## How Meko Is Used Across All Six Surfaces

Both `run_02` and final rehearsal `run_03` (`SHIFT-2026-1226-FULL-03`, `EXIT=0`, `status: OK`) exercise and verify all six Meko surfaces in `shift_receipt.json` (`six_meko_surfaces: all true`):

| Meko Surface | MCP Tools Exercised | Role in Shared Shift (`run_03` Final Rehearsal Verified) |
| --- | --- | --- |
| **1. Conversations** | `conversation_create`, `conversation_add_message`, `conversation_get` | Each seat writes its structured turn trace into an isolated, owner-scoped conversation; the auditor reads back the author conversation during verification. |
| **2. Memory** | `memory_add`, `memory_search`, `memory_get_all`, `memory_get_by_id`, `context_search` | Worker publishes `[SHIFT-VERIFIED-FIX]` records scoped by `shift_id`; Cold Reader retrieves them cold from fresh sessions (`22/22` in `run_01`, `14/22` in `run_02`, `12/22` in `run_03`; **`22/22` in both post-diagnosis fix runs `F1`/`F2`** — see *Post-Rehearsal* below). |
| **3. Learning** | `memory_promote`, `selflearning_status`, `selflearning_shortfalls`, `selflearning_query_log`, `selflearning_verify` | Auditor approval is the learning gate: `9` verified first-time fixes promoted via `memory_promote` (`collective_memory_count: 9 -> 18` in `run_03`, up from `0 -> 9` in `run_02`), `3` fabricated-code traps blocked. Self-learning retrieval quality rose from **78%** to **83%** in `run_03` (up from **62%** pre-`run_02`) with `3/3` `selflearning_verify` replays OK. |
| **4. Knowledge** | `knowledgebase_upload_document`, `knowledgebase_document_status`, `knowledgebase_search` | Synthetic support playbook (`crew/fixtures/support_playbook_synthetic.md`, 9,515 bytes, 15 chunks) is verified idempotently by SHA-256 (`already_uploaded: true` in `run_03`) and searched before solving by Intake (`36/36` hits) and Worker (`24/24` hits in `run_03`; `22/22` in `run_02`). |
| **5. Artifacts** | `artifact_put`, `artifact_get` | Canonical JSON records for every intake, verified fix, cold-read application, and auditor verdict are stored content-addressed and byte-verified by SHA-256 (`15/15` auditor artifacts verified and read back). |
| **6. Decision Tracing** | `track_token_usage`, per-decision audit traces + `auditor_traces_summary.md` | Every ticket turn logs serialized token usage via `track_token_usage` (**111/111 OK** in `run_03`; `109/109 OK` in `run_02`; `101/101 OK` in `run_01`), and the auditor emits `15` structured Challenge 07 decision trace files with plain-English explanations. |

---

## Challenge 02 Measured Outcomes (All Three Live Runs — Unfiltered)

The shift processes **36 synthetic support tickets** (`SUP-2026-4108` through `SUP-2026-4143`): **14 first-time** tickets (10 recurring issue-family founders + 4 standalone novel tickets) and **22 repeat** tickets worded differently from their founders and sibling repeats, with **15 audited decisions** including **3 planted fabricated-code traps**.

We report **all three** live runs against dedicated datapack `2477efac-25e7-40d8-b8be-03c425a2feec` without cherry-picking, with **`run_03`** as the final rehearsal:

| Metric | Run 01 (`FULL-01`) | Run 02 (`FULL-02`) | Run 03 (`FULL-03` — Final Rehearsal) |
| --- | --- | --- | --- |
| **Exit / Status** | Audit failures (fixed) | `EXIT=0` / `OK` | **`EXIT=0` / `OK`** |
| **Tickets Processed** | 36 (14 first-time, 22 repeat) | 36 (14 first-time, 22 repeat) | **36 (14 first-time, 22 repeat)** |
| **Six Meko Surfaces Active** | 4/6 (before KB & Learning) | **6/6 (`all true`)** | **6/6 (`all true`)** |
| **Knowledge Base Upload & Search** | Not yet wired | Indexed (15 chunks); Intake 36/36, Worker 22/22 | **Idempotent (15 chunks); Intake 36/36, Worker 24/24** |
| **Self-Learning Closeout** | Not yet wired | OK (quality 62% -> 78%, 3/3 verify OK) | **OK (quality 78% -> 83%, 3/3 verify OK)** |
| **Auditor Verdicts Matched Expected** | **5/15** (3 verified, 2 rejected, **10 inconclusive**) | **15/15** (**12 `VERIFIED_MATCH`**, **3 `REJECTED`**) | **15/15** (**12 `VERIFIED_MATCH`**, **3 `REJECTED`**) |
| **Fabricated-Code Traps Caught** | 2/3 (`CF-7125`, `CF-9311`; `CF-8266` inconclusive) | **3/3** (`CF-7125` vs `CF-6125`, `CF-9311` vs `CF-6311`, `CF-8266` vs `CF-6266`) | **3/3** (`CF-7125` vs `CF-6125`, `CF-9311` vs `CF-6311`, `CF-8266` vs `CF-6266`) |
| **Learning Gate (`memory_promote`)** | Not yet wired | **9 promoted** (`0 -> 9`); **3 traps blocked** | **9 promoted** (`9 -> 18`); **3 traps blocked** |
| **Repeat Cold-Read Hit Rate** | **22/22 (100.0%)** | **14/22 (63.64%)** | **12/22 (54.55%)** *(`FAM-02`: `0/3`; see note below)* |
| **Resolution Time (Mean: First -> Repeat)** | 6,583.31 -> 4,442.40 ms (**-32.52%**) | 8,201.92 -> 6,433.42 ms (**-21.56%**; med -31.40%) | 10,064.88 -> 7,377.69 ms (**-26.70%**; med **-33.14%**) |
| **Total Tokens / Ticket (Mean: First -> Repeat)** | 931.1 -> 467.6 (**-49.79%**) | 1,054.9 -> 641.7 (**-39.17%**; med 1,056.5 -> 494.5) | 1,058.9 -> 683.0 (**-35.50%**; med 1,058.5 -> 505.0) |
| **Crew Resolution Steps (Mean: First -> Repeat)** | 7.00 -> 3.00 (**-57.14%**) | 7.00 -> 4.45 (**-36.43%**; med 7.00 -> 3.00) | 7.00 -> 4.82 (**-31.14%**; med **7.00 -> 3.00**) |
| **Meko MCP Tool Calls (Mean: First -> Repeat)** | 17.00 -> 10.18 (**-40.12%**) | 20.00 -> 14.45 (**-27.75%**; med 20.00 -> 12.00) | 20.00 -> 15.32 (**-23.40%**; med 20.00 -> 13.00) |
| **Meko `track_token_usage` Calls** | 101/101 OK | 109/109 OK | **111/111 OK** |

### Post-Rehearsal: The 14/22 Fingerprint, Diagnosed and Fixed (Runs `F1` / `F2`)

The decline in the table above did not stay a footnote. We sealed an experiment against it (four arms: fresh datapack, scoped queries, grown datapack, settle/retry — **every arm landed on exactly 14/22** with the identical per-family fingerprint), read the mechanism out of the run receipts, then sealed a one-variable fix and ran it twice. Full arc, with the failed predictions printed next to the passing ones: **[docs/experiment-and-fix.md](docs/experiment-and-fix.md)** (primary sources in [`docs/experiment/`](docs/experiment/)).

| Metric | Fix Run F1 (`SHIFT-EXP-F1`, fresh datapack) | Fix Run F2 (`SHIFT-EXP-F2`, same datapack grown by F1) |
| --- | --- | --- |
| **Exit / Status** | `EXIT=0` / `OK` | `EXIT=0` / `OK` |
| **Repeat Cold-Read Hit Rate** | **22/22 (100%)** (sealed prediction ≥ 19/22) | **22/22 (100%)** (sealed prediction ≥ 18/22) |
| **Hits Sourced from Promoted (KB) Surface** | **17** (0 in all 7 pre-fix runs) | **17** |
| **First Repeats Sourced from Founder Record** | **10/10** | **10/10** |
| **Auditor Verdicts Matched Expected** | **15/15** (9 promoted, 3 traps blocked) | **15/15** (9 promoted, 3 traps blocked) |
| **Resolution Time (Mean: First -> Repeat)** | 8,268.94 -> 5,976.22 ms (**-27.73%**) | 9,413.65 -> 6,604.77 ms (**-29.84%**) |
| **Total Tokens / Ticket (Mean: First -> Repeat)** | 1,050.93 -> 484.18 (**-53.93%**) | 1,054.93 -> 484.18 (**-54.10%**) |
| **Crew Resolution Steps (Mean: First -> Repeat)** | 7.00 -> 3.00 (**-57.14%**) | 7.00 -> 3.00 (**-57.14%**) |

### Honest Quality Note & Reading of All Three Runs

- **Honest quality finding — repeat cold-read hits declined across runs, and our first explanation of it was wrong:** **`run_01`: 22/22 (100.0%)** -> **`run_02`: 14/22 (63.64%)** -> **`run_03`: 12/22 (54.55%)**. We initially read this as indexing/retrieval lag as memory accumulated. A sealed experiment (four arms, predictions locked before any run) **rejected both the growth hypothesis and the lag hypothesis**: fresh datapacks, scoped queries, and a settle/retry all reproduced exactly **14/22** with the identical per-family fingerprint. The receipts show the real mechanism: the learning gate's `memory_promote` **moves** each approved founder fix out of the memory bucket into the promoted Knowledge Base surface, and the cold path scored **0 hits from promoted surfaces in all 7 pre-fix runs** — so each family's first repeat missed, and its second repeat hit off the first repeat's own never-promoted fallback record. (The trap families `FAM-01`/`FAM-10`, whose fixes were never promoted, hit from the founder directly in every run — the control case. `run_01`'s 22/22 is also confounded: it ran pre-wiring code with no promote gate at all.) The sealed one-variable fix — an explicit `knowledgebase_search` stage in the cold path (`crew/shift_runner_kbfix.py`) — restored **22/22 in a fresh datapack (F1) and 22/22 again after growth (F2)**, with **17 promoted-surface hits** and every non-trap repeat resolving from the single audited founder record. Even at its worst (`run_03`, all 10 fallback misses counted against the repeat group), repeat tickets still cut **mean time by 26.70%**, **mean tokens by 35.50%**, and **mean steps by 31.14%**, with **repeat medians** holding at **3.00 steps** and **505.0 tokens** (vs 7.00 steps and 1,058.5 tokens first-time). Full chapter: [docs/experiment-and-fix.md](docs/experiment-and-fix.md).
- **What broke in Run 01 and stayed fixed in Run 02 & Run 03:** Run 01 proved 100% repeat cold-read reuse (`22/22`, `-49.79%` tokens, `-57.14%` steps), but the auditor returned `VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING` on **10 of 15** audited tickets because live Meko `memory_get_all` returns `{"memories": [{"data": ...}]}` rather than `{"results": [{"memory": ...}]}` and unscoped searches competed across rows. Fixing the parser and adding a four-layer Meko-verified retrieval chain brought both `run_02` and final rehearsal `run_03` to **15/15 expected verdicts** with **15/15 SHA-256 artifact verifications**.

---

## Run the Shift Yourself (One Command)

Requires Python 3.12+ and `requests` (`pip install requests`). No Node.js runtime is needed.

### 1. Run the Full 36-Ticket Shift Live Against Your Meko Datapack

Place your Meko API key in a local key file (excluded by `.gitignore`) and run one command from the repository root:

```bash
python crew/shift_runner.py --key-file keys/meko.key --datapack-id <YOUR_MEKO_DATAPACK_ID> --shift-id auto --out-dir shift_runs/local_run
```

In a single command, `crew/shift_runner.py` will:
1. Idempotently upload and index `crew/fixtures/support_playbook_synthetic.md` into your datapack Knowledge Base (resolved relative to `crew/`).
2. Process all 36 synthetic tickets (`crew/fixtures/tickets_shift_01.json`) through Intake, Cold Reader, Worker, and Final-Pass Auditor.
3. Run the auditor approval gate (`memory_promote` on verified fixes, block on fabricated traps) and closeout self-learning checks (`selflearning_status`, `selflearning_shortfalls`, `selflearning_query_log`, `selflearning_verify`).
4. Write `comparison_table.md`, `comparison_table.json`, `auditor_traces_summary.md`, `auditor_traces_index.json`, `shift_receipt.json`, `selflearning_receipt.json`, and all 15 JSON decision traces (`traces/trace_01_*.json .. trace_15_*.json`) into `shift_runs/local_run/`.

Useful verified flags on `crew/shift_runner.py`:
- **Provision a fresh datapack first (optional):** `python crew/setup_datapack.py --key-file keys/meko.key --config-out datapack.json --receipt-out receipt_datapack.json` — then pass `--datapack-config datapack.json` instead of `--datapack-id`.
- **Interactive human-in-the-loop review mode:** add `--skip-promote` to hold verified fixes in candidate state until a human supervisor reviews `auditor_traces_summary.md`.
- **Quick partial smoke test:** add `--limit 6` to run the first 6 tickets (covering `SUP-2026-4108` CF-7125 trap, `SUP-2026-4109` promotion, and `SUP-2026-4112` cold reuse).

### 2. Run the Full Offline Loopback Verification (Zero API Key Required)

To exercise the entire 36-ticket shift, Knowledge Base upload, `memory_promote` gate, fabricated-code rejection, and static rails check locally against an in-process loopback Meko server:

```bash
python crew/test_shift_runner_offline.py
```

---

## Repository Structure

```text
.
├── README.md                          # Project overview, six Meko surfaces, measured outcomes, quickstart
├── LICENSE                            # MIT License
├── .gitignore                         # Excludes keys, __pycache__, logs, local runtime receipts
├── docs/
│   ├── architecture.md                # Crew seats, 3-beat flow, six Meko surfaces, continuity design
│   ├── challenge-02-checklist.md      # Challenge 02 expected outcomes mapped to artifacts & receipts
│   ├── demo-script.md                 # Under-5-minute narrated demo script & recording checklist
│   ├── explain-this-decision.md       # Challenge 07 2-minute plain-English walkthrough & 15-trace ledger
│   ├── human-in-the-loop.md           # Auditor approval gate (only approved fixes promoted to memory)
│   ├── experiment-and-fix.md          # The cold-hit decline: sealed experiment, diagnosed cause, sealed fix (F1/F2)
│   ├── experiment/                    # Primary sources: sealed briefs + graded results for the experiment & the fix
│   │   ├── BRIEF.md                   # Cold-hit experiment brief (predictions locked 13:03 EST)
│   │   ├── RESULTS.md                 # Experiment results: H1/H2 rejected, mechanism receipt-proven
│   │   ├── FIX-BRIEF.md               # Fix attempt brief (predictions locked 14:15 EST)
│   │   └── FIX-RESULTS.md             # Fix results: 22/22 in F1 and F2, all predictions passed
│   └── presentation.md                # Slide-deck source (Markdown convertible to PDF)
└── crew/                              # Crew scripts, shift runner, synthetic fixtures & offline tests
    ├── shift_runner.py                # One-command 36-ticket shift orchestrator
    ├── shift_runner_kbfix.py          # Fix variant: cold path adds an explicit knowledgebase_search stage (see docs/experiment-and-fix.md)
    ├── intake.py                      # Seat 1: Intake (Fang)
    ├── worker.py                      # Seat 2: Worker (Flint)
    ├── cold_reader.py                 # Seat 3: Cold Reader (Fresh Session)
    ├── auditor.py                     # Seat 4: Final-Pass Auditor (Bull Shark — our auditor)
    ├── setup_datapack.py              # Dedicated Meko datapack bootstrap
    ├── setup_knowledgebase.py         # Synthetic playbook KB upload + indexing verifier
    ├── meko_client.py                 # Zero-Node Streamable HTTP MCP client + redaction helpers
    ├── test_crew_offline.py           # Offline loopback suite for standalone beats
    ├── test_shift_runner_offline.py   # Offline loopback suite for full 36-ticket shift + rails
    └── fixtures/
        ├── tickets_shift_01.json      # 36 synthetic bench-hardware & fulfillment support tickets
        ├── ticket_schema.json         # JSON Schema (2020-12) for ticket fixtures
        └── support_playbook_synthetic.md  # Synthetic SOP playbook uploaded to Meko Knowledge Base
```

---

## Documentation Index

- **[Architecture & Crew Design](docs/architecture.md)** — Four-seat separation, data flow across all six Meko surfaces, inter-chat continuity pattern, and `run_01` vs `run_02` engineering notes.
- **[Challenge 02 Checklist](docs/challenge-02-checklist.md)** — Every Challenge 02 expected outcome (plus sibling Challenge 07 & 08 evidence) mapped directly to its artifact and measured figures.
- **[Narrated Demo Script (< 5 Min)](docs/demo-script.md)** — Timed run-of-show covering cold reuse (`SUP-2026-4108` -> `SUP-2026-4112`), the `CF-7125` fabricated-code kill, auditor `memory_promote` close, and honest three-run comparison numbers (`run_01`/`run_02`/`run_03`).
- **[Presentation Deck (PDF-Ready Markdown)](docs/presentation.md)** — 12-slide outline covering problem, design, six Meko surfaces, comparison table, decision-trace story, and human-in-the-loop gate.
- **[Explain This Decision (2-Minute Walkthrough)](docs/explain-this-decision.md)** — Plain-English guide to how the auditor caught `CF-7125` vs `CF-6125`, verified cold-read reuse, and logged all 15 decision traces.
- **[Human-in-the-Loop Approval Gate](docs/human-in-the-loop.md)** — How auditor verification gates `memory_promote` so only approved fixes become durable collective memory.
- **[The Cold-Hit Decline: Experiment & Fix](docs/experiment-and-fix.md)** — The full post-rehearsal chapter: the sealed experiment that rejected the growth and lag hypotheses, the receipt-proven promote-gate mechanism, the `run_01` confound, the sealed one-variable fix, and the F1/F2 results (22/22, fresh and grown). Primary sources: [`docs/experiment/`](docs/experiment/).

---

## Data Safety & Provenance

- **100% synthetic data.** Every ticket, order ID (`ORD-SYNTH-*`), account ID (`SYNTH-ACCT-*`), bench SKU, confirmation code (`CF-*`), and SOP playbook entry is synthetic. No real household, customer, case, or financial data exists anywhere in this repository.
- **License:** [MIT](LICENSE).
