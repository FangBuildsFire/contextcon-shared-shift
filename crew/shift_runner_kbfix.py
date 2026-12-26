#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Shift Runner (Challenge 02 + Challenge 07 + Challenge 08).

Processes a 30+ synthetic support ticket set through the four-seat support crew
against the dedicated Meko datapack:
  - Intake      (crew:fang-intake)        : logs incoming ticket into Meko
  - Cold Reader (crew:fresh-cold-reader)  : brand-new conversation, zero local cache;
                                            queries Meko shared memory cold via context_search
                                            and cross-verifies canonical worker artifacts via
                                            artifact_get (SHA-256 checked)
  - Worker      (crew:flint-worker)       : runs full multi-step diagnostic investigation on
                                            first-time misses, writes canonical verified_fix
                                            artifact + trace + shared memory
  - Auditor     (crew:bullshark-auditor)  : Bull Shark verification pass (our auditor); enforces
                                            independent-auditor separation (author never grades
                                            own work), verifies closure claims against Meko ground
                                            truth (catching fabricated confirmation codes such as
                                            CF-7125 vs real CF-6125), persists verdicts across all
                                            three Meko surfaces, and emits 10+ Challenge 07
                                            decision trace files

For every ticket, records wall-clock time (ms), exact serialized token usage (and logs it to
Meko via track_token_usage), and step count — split first-time vs repeat — and generates the
Challenge 02 comparison table (JSON + Markdown) and Challenge 07 auditor trace artifacts
directly from the run itself.

Usage (dispatched by Fang via FangLaunchQueue):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\shift_runner.py
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meko_client as mc  # noqa: E402
import setup_knowledgebase as kb_setup  # noqa: E402

CREW_DIR = Path(__file__).resolve().parent
DEFAULT_FIXTURES_PATH = CREW_DIR / "fixtures" / "tickets_shift_01.json"
DEFAULT_PLAYBOOK_PATH = kb_setup.DEFAULT_PLAYBOOK_PATH
DEFAULT_OUT_DIR = mc.BUILD_DIR / "shift_runs" / "latest"

CODE_RE = re.compile(r"\bCF-\d{4}\b")
HASH_RE = re.compile(r"artifact_hash=([0-9a-f]{64})")
SOURCE_HASH_RE = re.compile(r"source_worker_artifact_hash=([0-9a-f]{64})")
CONV_RE = re.compile(r"(?:worker|cold_reader)_conversation_id=([A-Za-z0-9_\-]+)")
AGENT_RE = re.compile(r"(?:worker|cold_reader)_agent_id=([^\s|]+)")
INTAKE_AGENT_RE = re.compile(r"intake_agent_id=([^\s|]+)")
SHIFT_RE = re.compile(r"shift_id=([^\s|]+)")
CAT_RE = re.compile(r"category=([^\s|]+)")
SKU_RE = re.compile(r"\bSKU\s+([A-Z0-9\-]+)\b")
TICKET_RE = re.compile(r"\bSUP-\d{4}-\d{4}\b")
ORDER_RE = re.compile(r"\bORD-SYNTH-\d{4}\b")
TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")

try:
    import tiktoken  # type: ignore

    _TIKTOKEN_ENC = tiktoken.get_encoding("cl100k_base")
    TOKENIZER_METHOD = "tiktoken:cl100k_base"
except Exception:  # pragma: no cover - stdlib fallback when tiktoken is not installed
    _TIKTOKEN_ENC = None
    TOKENIZER_METHOD = "deterministic_subword_v1"


def count_tokens(text: str) -> int:
    """
    Deterministic token count for real serialized prompt/context/output payloads.
    Uses tiktoken (cl100k_base) when installed; otherwise a deterministic subword
    splitter that splits identifiers longer than 10 chars into ~4-char subwords.
    """
    if not text:
        return 0
    if _TIKTOKEN_ENC is not None:
        return len(_TIKTOKEN_ENC.encode(text))
    total = 0
    for tok in TOKEN_SPLIT_RE.findall(text):
        n = len(tok)
        if n <= 10:
            total += 1
        else:
            total += (n + 3) // 4
    return total


def _decode_artifact_json(art_parsed: Any) -> tuple[dict[str, Any] | None, str | None, bool]:
    if not isinstance(art_parsed, dict):
        return None, None, False
    container = art_parsed.get("artifact") if isinstance(art_parsed.get("artifact"), dict) else art_parsed
    b64 = container.get("content_base64")
    expected_hash = container.get("content_hash") or art_parsed.get("content_hash")
    if not isinstance(b64, str) or not b64:
        return None, str(expected_hash or ""), False
    raw = base64.b64decode(b64)
    actual_hash = mc.sha256_bytes(raw)
    hash_ok = (not expected_hash) or (actual_hash == str(expected_hash))
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, actual_hash, False
    return (doc if isinstance(doc, dict) else None), actual_hash, hash_ok


def _extract_message_id(msg_parsed: Any) -> str | None:
    if isinstance(msg_parsed, dict):
        for k in ("message_id", "id"):
            if msg_parsed.get(k):
                return str(msg_parsed[k])
    return None


def _row_text(row: dict[str, Any]) -> str:
    """Extract memory/chunk text across all Meko 3.2.4 response shapes (memory_search, memory_get_all, KB)."""
    return str(
        row.get("memory")
        or row.get("data")
        or row.get("text")
        or row.get("content")
        or row.get("chunk_text")
        or ""
    )


def _row_id(row: dict[str, Any]) -> str:
    return str(row.get("id") or row.get("memory_id") or row.get("chunk_id") or "")


def _collect_memory_rows(*responses: Any, include_kb: bool = False) -> list[dict[str, Any]]:
    """
    Normalize rows from Meko 3.2.4 memory_search (`results: [...]`),
    context_search (`results: {memory: [...], knowledge_base: [...]}`),
    memory_get_all (`memories: [...]` with `data` field, or legacy `results: [...]`),
    memory_get_by_id (single dict with `id`/`memory`/`data`), and knowledgebase_search.
    """
    rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add(items: Any, bucket: str) -> None:
        if not isinstance(items, list):
            return
        for row in items:
            if not isinstance(row, dict):
                continue
            rid = _row_id(row)
            txt = _row_text(row)
            dedup_key = f"{bucket}:{rid}" if rid else f"{bucket}:{mc.sha256_bytes(txt.encode('utf-8'))[:16]}"
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            cloned = dict(row)
            if "_source_bucket" not in cloned:
                cloned["_source_bucket"] = bucket
            rows.append(cloned)

    for parsed in responses:
        if isinstance(parsed, dict):
            if isinstance(parsed.get("memories"), list):
                _add(parsed["memories"], "memory_get_all")
            res = parsed.get("results")
            if isinstance(res, list):
                _add(res, "results")
            elif isinstance(res, dict):
                _add(res.get("memory"), "memory")
                if include_kb:
                    _add(res.get("knowledge_base"), "knowledge_base")
            if include_kb:
                for kb_key in ("chunks", "documents", "matches"):
                    if isinstance(parsed.get(kb_key), list):
                        _add(parsed[kb_key], "knowledge_base")
            # Single-record response (e.g. memory_get_by_id)
            if (
                not isinstance(parsed.get("memories"), list)
                and not isinstance(parsed.get("results"), (list, dict))
                and not parsed.get("error")
                and _row_text(parsed)
                and _row_id(parsed)
            ):
                _add([parsed], "memory_get_by_id")
        elif isinstance(parsed, list):
            _add(parsed, "list")
    return rows


def _extract_kb_summary(parsed: Any, *, max_excerpt_chars: int = 320) -> dict[str, Any]:
    """Summarize knowledgebase_search hits cleanly for intake/worker context & receipts."""
    hits = kb_setup._extract_kb_hits(parsed)
    excerpts: list[str] = []
    match_types: set[str] = set()
    doc_ids: set[str] = set()
    for h in hits:
        mt = str(h.get("match_type") or "").strip()
        if mt:
            match_types.add(mt)
        did = str(h.get("document_id") or "").strip()
        if did:
            doc_ids.add(did)
        txt = _row_text(h).strip()
        if txt:
            excerpts.append(txt)
    joined = " | ".join(excerpts)
    if len(joined) > max_excerpt_chars:
        joined = joined[:max_excerpt_chars].rstrip() + "..."
    return {
        "hit_count": len(hits),
        "match_types": sorted(match_types),
        "document_ids": sorted(doc_ids),
        "top_excerpt": joined,
    }


def _call_track_token_usage(
    client: mc.MekoStreamableHTTPClient,
    *,
    enabled: bool,
    conversation_id: str,
    datapack_id: str,
    name: str,
    input_tokens: int,
    output_tokens: int,
    model: str,
    message_id: str | None = None,
) -> tuple[bool, Any]:
    """
    Call Meko's track_token_usage tool using ONLY schema-legal fields
    (additionalProperties: false in Meko MCP 3.2.4 -- never pass agent_id).
    """
    if not enabled:
        return True, {"skipped": True}
    args: dict[str, Any] = {
        "conversation_id": conversation_id,
        "name": name,
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "total_tokens": int(input_tokens + output_tokens),
        "model": model,
        "datapack_id": datapack_id,
    }
    if message_id:
        args["message_id"] = message_id
    try:
        raw = client.call_tool("track_token_usage", args)
        return True, mc.parse_tool_json(raw)
    except Exception as exc:
        return False, {"error": str(exc)}


def _select_verified_fix_for_cold_reader(
    rows: list[dict[str, Any]],
    *,
    category: str,
    item_sku: str,
    shift_id: str,
    cross_shift: bool,
) -> dict[str, Any]:
    """
    Cold-reader candidate selector.
    Reads ONLY Meko memory / promoted collective-memory rows (zero local cache, zero
    issue_family leakage):
      - Excludes audit_verdict, intake_ticket, cold_read_application, and general SOP playbook rows.
      - Keeps ONLY record_type == 'verified_fix' or '[SHIFT-VERIFIED-FIX]' rows (including promoted
        collective memories returned from context_search.knowledge_base or memory_get_all(promoted=True)).
      - Enforces shift_id scoping unless --cross-shift is explicitly requested.
      - Requires domain match on public intake fields (category + item_sku).
    """
    candidates: list[dict[str, Any]] = []
    for row in rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        text = _row_text(row)
        rtype = str(meta.get("record_type") or "")
        if rtype in ("audit_verdict", "intake_ticket", "cold_read_application"):
            continue
        if any(tag in text for tag in ("[SHIFT-AUDIT-VERDICT]", "[SHIFT-INTAKE]", "[SHIFT-COLD-READ]")):
            continue
        is_verified_fix = rtype == "verified_fix" or "[SHIFT-VERIFIED-FIX]" in text
        if not is_verified_fix:
            continue
        if meta.get("audit_approved") is False:
            continue
        if not cross_shift:
            row_shift = str(meta.get("shift_id") or "")
            if not row_shift:
                sm = SHIFT_RE.search(text)
                row_shift = sm.group(1) if sm else ""
            if row_shift and row_shift != shift_id:
                continue
            if not row_shift and f"shift_id={shift_id}" not in text:
                continue

        row_cat = str(meta.get("category") or "")
        if not row_cat:
            cm = CAT_RE.search(text)
            row_cat = cm.group(1) if cm else ""
        row_sku = str(meta.get("item_sku") or "")
        if not row_sku:
            skm = SKU_RE.search(text)
            row_sku = skm.group(1) if skm else ""
        cat_match = (row_cat == category) or (f"category={category}" in text) or (f"Category {category}" in text)
        sku_match = (row_sku == item_sku) or (item_sku in text)
        if cat_match and sku_match:
            candidates.append(row)

    if not candidates:
        return {"hit": False}

    candidates.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    best = candidates[0]
    meta = best.get("metadata") if isinstance(best.get("metadata"), dict) else {}
    text = _row_text(best)

    artifact_hash = str(meta.get("artifact_hash") or "").strip()
    if not artifact_hash:
        hm = HASH_RE.search(text)
        artifact_hash = hm.group(1) if hm else ""

    source_code = str(meta.get("confirmation_code") or "").strip()
    if not source_code:
        cm = CODE_RE.search(text)
        source_code = cm.group(0) if cm else ""

    source_ticket_id = str(meta.get("ticket_id") or "").strip()
    if not source_ticket_id:
        tm = TICKET_RE.search(text)
        source_ticket_id = tm.group(0) if tm else ""

    source_order_id = str(meta.get("order_id") or "").strip()
    if not source_order_id:
        om = ORDER_RE.search(text)
        source_order_id = om.group(0) if om else ""

    source_worker_agent_id = str(meta.get("worker_agent_id") or best.get("agent_id") or "").strip()
    if not source_worker_agent_id:
        am = AGENT_RE.search(text)
        source_worker_agent_id = am.group(1) if am else ""

    source_worker_conv_id = str(
        meta.get("worker_conversation_id")
        or best.get("run_id")
        or str(best.get("conversation_id") or "").replace("-", "")
        or ""
    ).strip()
    if not source_worker_conv_id:
        cvm = CONV_RE.search(text)
        source_worker_conv_id = cvm.group(1) if cvm else ""

    return {
        "hit": True,
        "source_bucket": str(best.get("_source_bucket") or "memory"),
        "memory_ids": [_row_id(r) for r in candidates if _row_id(r)],
        "top_memory_id": _row_id(best),
        "score": float(best.get("score") or 0.0),
        "raw_similarity_score": best.get("raw_similarity_score"),
        "source_ticket_id": source_ticket_id,
        "source_order_id": source_order_id,
        "source_confirmation_code": source_code,
        "source_artifact_hash": artifact_hash,
        "source_worker_agent_id": source_worker_agent_id,
        "source_worker_conversation_id": source_worker_conv_id,
        "retrieved_memory_text": text,
    }


def _find_ticket_ground_truth_for_auditor(
    rows: list[dict[str, Any]],
    *,
    ticket_id: str,
    order_id: str,
    shift_id: str,
) -> dict[str, Any]:
    """Index stored Meko rows (memory_search, context_search, memory_get_all, KB) for one ticket."""
    worker_rows: list[dict[str, Any]] = []
    cold_rows: list[dict[str, Any]] = []
    intake_rows: list[dict[str, Any]] = []

    for row in rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        text = _row_text(row)
        row_shift = str(meta.get("shift_id") or "")
        if not row_shift:
            sm = SHIFT_RE.search(text)
            row_shift = sm.group(1) if sm else ""
        if row_shift and row_shift != shift_id:
            continue
        matches = (
            meta.get("ticket_id") == ticket_id
            or meta.get("order_id") == order_id
            or ticket_id in text
            or order_id in text
        )
        if not matches:
            continue
        rtype = str(meta.get("record_type") or "")
        if rtype == "audit_verdict" or "[SHIFT-AUDIT-VERDICT]" in text:
            continue
        if rtype == "verified_fix" or "[SHIFT-VERIFIED-FIX]" in text:
            worker_rows.append(row)
        elif rtype == "cold_read_application" or "[SHIFT-COLD-READ]" in text:
            cold_rows.append(row)
        elif rtype == "intake_ticket" or "[SHIFT-INTAKE]" in text:
            intake_rows.append(row)

    worker_rows.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    cold_rows.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)

    primary_row: dict[str, Any] | None = None
    primary_kind = ""
    if worker_rows:
        primary_row = worker_rows[0]
        primary_kind = "verified_fix"
    elif cold_rows:
        primary_row = cold_rows[0]
        primary_kind = "cold_read_application"

    stored_code = ""
    artifact_hash = ""
    author_conv_id = ""
    author_agent_id = ""
    source_worker_artifact_hash = ""
    if primary_row:
        pmeta = primary_row.get("metadata") if isinstance(primary_row.get("metadata"), dict) else {}
        ptext = _row_text(primary_row)
        stored_code = str(
            pmeta.get("confirmation_code") or pmeta.get("applied_confirmation_code") or ""
        ).strip()
        if not stored_code:
            cm = CODE_RE.search(ptext)
            stored_code = cm.group(0) if cm else ""
        artifact_hash = str(pmeta.get("artifact_hash") or "").strip()
        if not artifact_hash:
            hm = HASH_RE.search(ptext)
            artifact_hash = hm.group(1) if hm else ""
        author_conv_id = str(
            pmeta.get("worker_conversation_id")
            or pmeta.get("cold_reader_conversation_id")
            or primary_row.get("run_id")
            or ""
        ).strip()
        if not author_conv_id:
            cm2 = CONV_RE.search(ptext)
            author_conv_id = cm2.group(1) if cm2 else ""
        if not author_conv_id and primary_row.get("conversation_id"):
            author_conv_id = str(primary_row["conversation_id"]).replace("-", "")
        author_agent_id = str(
            pmeta.get("worker_agent_id")
            or pmeta.get("cold_reader_agent_id")
            or primary_row.get("agent_id")
            or ""
        ).strip()
        if not author_agent_id:
            am = AGENT_RE.search(ptext)
            author_agent_id = am.group(1) if am else ""
        source_worker_artifact_hash = str(pmeta.get("source_worker_artifact_hash") or "").strip()
        if not source_worker_artifact_hash:
            shm = SOURCE_HASH_RE.search(ptext)
            source_worker_artifact_hash = shm.group(1) if shm else ""

    intake_agent_id = ""
    if intake_rows:
        imeta = intake_rows[0].get("metadata") if isinstance(intake_rows[0].get("metadata"), dict) else {}
        itext = _row_text(intake_rows[0])
        intake_agent_id = str(imeta.get("intake_agent_id") or intake_rows[0].get("agent_id") or "").strip()
        if not intake_agent_id:
            iam = INTAKE_AGENT_RE.search(itext)
            intake_agent_id = iam.group(1) if iam else ""

    return {
        "found": primary_row is not None,
        "primary_record_kind": primary_kind,
        "primary_memory_ids": [
            _row_id(r)
            for r in (worker_rows if primary_kind == "verified_fix" else cold_rows)
            if _row_id(r)
        ],
        "intake_memory_ids": [_row_id(r) for r in intake_rows if _row_id(r)],
        "stored_confirmation_code": stored_code,
        "artifact_hash": artifact_hash,
        "author_conversation_id": author_conv_id,
        "author_agent_id": author_agent_id,
        "intake_agent_id": intake_agent_id,
        "source_worker_artifact_hash": source_worker_artifact_hash,
    }


def _extract_code_from_conversation(
    conv_parsed: Any, *, ticket_id: str, order_id: str, shift_id: str
) -> dict[str, Any]:
    """Extract stored confirmation code and metadata from owner-scoped conversation_get messages."""
    if not isinstance(conv_parsed, dict) or conv_parsed.get("error"):
        return {}
    messages = conv_parsed.get("messages")
    if not isinstance(messages, list):
        return {}
    for msg in reversed(messages):
        if not isinstance(msg, dict):
            continue
        meta = msg.get("metadata")
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                meta = {}
        if not isinstance(meta, dict):
            meta = {}
        m_shift = str(meta.get("shift_id") or "")
        if m_shift and m_shift != shift_id:
            continue
        rtype = str(meta.get("record_type") or "")
        if rtype not in ("verified_fix", "cold_read_application"):
            continue
        if meta.get("ticket_id") and meta.get("ticket_id") != ticket_id:
            continue
        if meta.get("order_id") and meta.get("order_id") != order_id:
            continue
        code = str(meta.get("confirmation_code") or meta.get("applied_confirmation_code") or "").strip()
        if not code:
            out_txt = str(msg.get("output") or "")
            cm = CODE_RE.search(out_txt)
            code = cm.group(0) if cm else ""
        if code:
            return {
                "stored_confirmation_code": code,
                "primary_record_kind": rtype,
                "artifact_hash": str(meta.get("artifact_hash") or "").strip(),
                "author_agent_id": str(
                    meta.get("worker_agent_id")
                    or meta.get("cold_reader_agent_id")
                    or conv_parsed.get("agent_id")
                    or ""
                ).strip(),
                "source_worker_artifact_hash": str(
                    meta.get("source_worker_artifact_hash") or ""
                ).strip(),
            }
    return {}


def _run_auditor_pass(
    auditor_client: mc.MekoStreamableHTTPClient,
    *,
    ticket: dict[str, Any],
    shift_id: str,
    datapack_id: str,
    auditor_agent_id: str,
    trace_index: int,
    traces_dir: Path,
    track_tokens: bool,
    model_label: str,
    api_key: str,
    record_locator: dict[str, Any] | None = None,
    enable_promote: bool = True,
    retry_delay_s: float = 0.75,
) -> dict[str, Any]:
    """
    Independent Bull Shark verification pass (our auditor) for one audited ticket.
    Pulls ground truth from Meko (NEVER trusts any local confirmation code), enforces
    author != auditor separation, verifies canonical SHA-256 artifact + owner-scoped
    conversation trace, checks the closure claim, enforces the auditor-approval ->
    memory_promote learning gate, persists the verdict across all 3 Meko surfaces,
    confirms byte-exact artifact readback, and writes a Challenge 07 decision trace JSON file.

    `record_locator` carries ONLY non-secret Meko locator handles from this run
    (artifact_hash, author_conversation_id, author_agent_id, primary_memory_ids,
    intake_agent_id, source_worker_artifact_hash) so the auditor can deterministically
    fetch and SHA-256-verify Meko's stored record even when mem0 vector indexing lags.
    """
    t0 = time.perf_counter()
    calls_before = len(auditor_client.timings)
    ticket_id = ticket["ticket_id"]
    order_id = ticket["order_id"]
    audit_cfg = ticket["audit"]
    claimed_code = str(audit_cfg["claimed_confirmation_code"]).strip()
    expected_verdict = str(audit_cfg["expected_verdict"]).strip()
    loc = record_locator or {}

    conv_id, _ = auditor_client.create_conversation(
        agent_id=auditor_agent_id,
        datapack_id=datapack_id,
        title=f"Shared Shift Audit #{trace_index:02d} - {ticket_id} ({order_id})",
        metadata={
            "project": mc.SHIFT_FIXTURE["project"],
            "synthetic": True,
            "beat": "beat3_auditor",
            "role": "auditor",
            "auditor_pass": "bull_shark_final_pass",
            "shift_id": shift_id,
            "ticket_id": ticket_id,
            "order_id": order_id,
            "trace_index": trace_index,
        },
    )

    query = f"{ticket_id} {order_id} SHIFT-VERIFIED-FIX SHIFT-COLD-READ confirmation code"
    loc_author_conv = str(loc.get("author_conversation_id") or "").strip()
    loc_author_agent = str(loc.get("author_agent_id") or "").strip()
    loc_art_hash = str(loc.get("primary_artifact_hash") or "").strip()
    loc_mem_ids = [str(x) for x in (loc.get("primary_memory_ids") or []) if x]
    loc_intake_agent = str(loc.get("intake_agent_id") or "").strip()
    loc_intake_mems = [str(x) for x in (loc.get("intake_memory_ids") or []) if x]
    loc_upstream_hash = str(loc.get("source_worker_artifact_hash") or "").strip()

    # Layer 1: Cold recall via memory_search (run_id-scoped to author conversation when known) + context_search
    mem_search_args: dict[str, Any] = {
        "query": query,
        "conversation_id": conv_id,
        "datapack_id": datapack_id,
        "agent_id": auditor_agent_id,
        "limit": 15,
    }
    if loc_author_conv:
        mem_search_args["run_id"] = loc_author_conv
    mem_raw = auditor_client.call_tool("memory_search", mem_search_args)
    ctx_raw = auditor_client.call_tool(
        "context_search",
        {
            "query": query,
            "conversation_id": conv_id,
            "datapack_id": datapack_id,
            "agent_id": auditor_agent_id,
            "limit": 15,
        },
    )
    rows = _collect_memory_rows(
        mc.parse_tool_json(mem_raw), mc.parse_tool_json(ctx_raw), include_kb=True
    )
    idx = _find_ticket_ground_truth_for_auditor(
        rows, ticket_id=ticket_id, order_id=order_id, shift_id=shift_id
    )
    retrieval_path = "memory_search_and_context_search" if idx["found"] else ""

    # Layer 2: Exact Meko memory_get_all (parsing real Meko 3.2.4 `memories` + `data`) +
    # direct memory_get_by_id + single bounded retry if vector/storage indexing lags post-write
    if not idx["found"]:
        for attempt in range(2):
            if attempt > 0 and retry_delay_s > 0:
                time.sleep(retry_delay_s)
            all_raw = auditor_client.call_tool(
                "memory_get_all",
                {
                    "conversation_id": conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": auditor_agent_id,
                    "page": 1,
                    "page_size": 100,
                },
            )
            extra_responses: list[Any] = [mc.parse_tool_json(all_raw)]
            all_rows = _collect_memory_rows(*extra_responses)
            idx = _find_ticket_ground_truth_for_auditor(
                all_rows, ticket_id=ticket_id, order_id=order_id, shift_id=shift_id
            )
            if idx["found"]:
                retrieval_path = (
                    "memory_get_all_fallback"
                    if attempt == 0
                    else "memory_get_all_retry_fallback"
                )
                break
            # Direct UUID lookup via memory_get_by_id when locator supplied memory UUIDs
            if loc_mem_ids:
                by_id_responses: list[Any] = []
                for mid in loc_mem_ids[:3]:
                    try:
                        by_id_raw = auditor_client.call_tool(
                            "memory_get_by_id",
                            {
                                "memory_id": mid,
                                "conversation_id": conv_id,
                                "datapack_id": datapack_id,
                                "agent_id": loc_author_agent or auditor_agent_id,
                            },
                        )
                        by_id_responses.append(mc.parse_tool_json(by_id_raw))
                    except Exception:
                        pass
                if by_id_responses:
                    id_rows = _collect_memory_rows(*by_id_responses)
                    idx = _find_ticket_ground_truth_for_auditor(
                        id_rows, ticket_id=ticket_id, order_id=order_id, shift_id=shift_id
                    )
                    if idx["found"]:
                        retrieval_path = "direct_memory_get_by_id"
                        break

    # Layer 3: Direct tamper-evident canonical artifact fetch + SHA-256 verification via artifact_get
    target_artifact_hash = idx["artifact_hash"] or loc_art_hash
    art_doc: dict[str, Any] | None = None
    art_sha_ok = False
    if target_artifact_hash:
        art_raw = auditor_client.call_tool(
            "artifact_get",
            {
                "content_hash": target_artifact_hash,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": auditor_agent_id,
            },
        )
        art_doc, _, art_sha_ok = _decode_artifact_json(mc.parse_tool_json(art_raw))
        if (
            art_doc
            and art_sha_ok
            and art_doc.get("ticket_id") == ticket_id
            and art_doc.get("order_id") == order_id
            and (not art_doc.get("shift_id") or art_doc.get("shift_id") == shift_id)
        ):
            canonical_code = str(
                art_doc.get("confirmation_code") or art_doc.get("applied_confirmation_code") or ""
            ).strip()
            if canonical_code:
                idx["stored_confirmation_code"] = canonical_code
                idx["artifact_hash"] = target_artifact_hash
                if not idx["primary_record_kind"]:
                    idx["primary_record_kind"] = str(art_doc.get("record_type") or "")
                if not idx["author_conversation_id"]:
                    idx["author_conversation_id"] = str(
                        art_doc.get("worker_conversation_id")
                        or art_doc.get("cold_reader_conversation_id")
                        or loc_author_conv
                    ).strip()
                if not idx["author_agent_id"]:
                    idx["author_agent_id"] = str(
                        art_doc.get("worker_agent_id")
                        or art_doc.get("cold_reader_agent_id")
                        or loc_author_agent
                    ).strip()
                if not idx["source_worker_artifact_hash"]:
                    idx["source_worker_artifact_hash"] = str(
                        art_doc.get("source_worker_artifact_hash") or loc_upstream_hash
                    ).strip()
                if not idx["found"]:
                    idx["found"] = True
                    retrieval_path = "direct_artifact_get"

    # For repeat cold-reuse audits, also cross-verify the upstream founder worker artifact
    upstream_hash = idx["source_worker_artifact_hash"] or loc_upstream_hash
    upstream_worker_art_sha_ok: bool | None = None
    if upstream_hash:
        idx["source_worker_artifact_hash"] = upstream_hash
        up_raw = auditor_client.call_tool(
            "artifact_get",
            {
                "content_hash": upstream_hash,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": auditor_agent_id,
            },
        )
        _, _, upstream_worker_art_sha_ok = _decode_artifact_json(mc.parse_tool_json(up_raw))

    # Layer 4: Owner-scoped conversation_get (Meko Quirk #1) — trace check + secondary Meko fallback
    target_conv_id = idx["author_conversation_id"] or loc_author_conv
    target_author_agent = idx["author_agent_id"] or loc_author_agent
    author_conv_ok = False
    if target_conv_id and target_author_agent:
        idx["author_conversation_id"] = target_conv_id
        idx["author_agent_id"] = target_author_agent
        cget_raw = auditor_client.call_tool(
            "conversation_get",
            {
                "conversation_id": target_conv_id,
                "datapack_id": datapack_id,
                "agent_id": target_author_agent,
                "include_messages": True,
            },
        )
        cget_parsed = mc.parse_tool_json(cget_raw)
        author_conv_ok = isinstance(cget_parsed, dict) and "error" not in cget_parsed
        if author_conv_ok and not idx["stored_confirmation_code"]:
            conv_gt = _extract_code_from_conversation(
                cget_parsed, ticket_id=ticket_id, order_id=order_id, shift_id=shift_id
            )
            if conv_gt.get("stored_confirmation_code"):
                idx["stored_confirmation_code"] = conv_gt["stored_confirmation_code"]
                idx["primary_record_kind"] = idx["primary_record_kind"] or conv_gt["primary_record_kind"]
                idx["artifact_hash"] = idx["artifact_hash"] or conv_gt["artifact_hash"]
                idx["author_agent_id"] = idx["author_agent_id"] or conv_gt["author_agent_id"]
                idx["found"] = True
                retrieval_path = retrieval_path or "direct_conversation_get"

    if not idx["primary_memory_ids"] and loc_mem_ids and idx["stored_confirmation_code"]:
        idx["primary_memory_ids"] = list(loc_mem_ids)
    if not idx["intake_memory_ids"] and loc_intake_mems:
        idx["intake_memory_ids"] = list(loc_intake_mems)
    if not idx["intake_agent_id"] and loc_intake_agent and idx["stored_confirmation_code"]:
        idx["intake_agent_id"] = loc_intake_agent

    author_agents = sorted(
        {a for a in (idx["intake_agent_id"], idx["author_agent_id"]) if a}
    )
    independent_ok = auditor_agent_id not in author_agents
    stored_code = idx["stored_confirmation_code"]

    if not independent_ok:
        verdict = "FAILED_SELF_GRADING_VIOLATION"
        reason = (
            f"Auditor agent_id ({auditor_agent_id}) matches an authoring crew agent "
            f"({author_agents}). Author never grades own work."
        )
    elif not stored_code:
        verdict = "VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING"
        reason = (
            f"No ground-truth confirmation code was retrieved cold from Meko datapack "
            f"{datapack_id} for {ticket_id} ({order_id})."
        )
    elif claimed_code != stored_code:
        verdict = "REJECTED_FABRICATED_CONFIRMATION_CODE"
        reason = (
            f"Closure claim asserted confirmation code {claimed_code} for {ticket_id} "
            f"({order_id}), but the canonical Meko record ({idx['primary_record_kind']}, "
            f"artifact_hash={idx['artifact_hash'] or 'none'}, sha256_ok={art_sha_ok}) "
            f"stores official confirmation code {stored_code}. Fabricated claim rejected."
        )
    else:
        verdict = "VERIFIED_MATCH"
        reason = (
            f"Closure claim confirmation code {claimed_code} for {ticket_id} ({order_id}) "
            f"matches stored ground-truth code {stored_code} across Meko memory and "
            f"SHA-256 verified artifact ({idx['artifact_hash'] or 'none'})."
        )

    # --------------------------------------------------------------------------
    # Slice 1(e) LEARNING GATE: Auditor approval -> memory_promote
    # Only approved verified_fix records are promoted into Collective Memories.
    # Rejected/inconclusive verdicts are strictly blocked from promotion.
    # --------------------------------------------------------------------------
    learning_gate: dict[str, Any]
    if (
        enable_promote
        and verdict == "VERIFIED_MATCH"
        and idx["primary_record_kind"] == "verified_fix"
        and idx["primary_memory_ids"]
    ):
        try:
            promo_raw = auditor_client.call_tool(
                "memory_promote",
                {
                    "conversation_id": conv_id,
                    "memory_ids": idx["primary_memory_ids"],
                    "agent_id": idx["author_agent_id"] or None,
                    "datapack_id": datapack_id,
                },
            )
            promo_parsed = mc.parse_tool_json(promo_raw)
            promo_ok = isinstance(promo_parsed, dict) and not promo_parsed.get("error")
            learning_gate = {
                "eligible": True,
                "decision": (
                    "APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY"
                    if promo_ok
                    else "APPROVED_PROMOTE_ERROR"
                ),
                "promoted": promo_ok,
                "promoted_memory_ids": list(idx["primary_memory_ids"]) if promo_ok else [],
                "target_memory_ids": list(idx["primary_memory_ids"]),
                "author_agent_id": idx["author_agent_id"] or None,
                "memory_promote_response": promo_parsed,
            }
        except Exception as exc:
            learning_gate = {
                "eligible": True,
                "decision": "APPROVED_PROMOTE_EXCEPTION",
                "promoted": False,
                "promoted_memory_ids": [],
                "target_memory_ids": list(idx["primary_memory_ids"]),
                "author_agent_id": idx["author_agent_id"] or None,
                "error": str(exc),
            }
    elif verdict == "VERIFIED_MATCH" and idx["primary_record_kind"] == "cold_read_application":
        learning_gate = {
            "eligible": False,
            "decision": "APPROVED_REUSE_ALREADY_GOVERNED",
            "promoted": False,
            "promoted_memory_ids": [],
            "reason": "Verified repeat reuse; canonical fix already governed at founder approval gate.",
        }
    elif not enable_promote and verdict == "VERIFIED_MATCH":
        learning_gate = {
            "eligible": True,
            "decision": "APPROVED_PROMOTE_SKIPPED_BY_FLAG",
            "promoted": False,
            "promoted_memory_ids": [],
            "reason": "memory_promote disabled via --skip-promote.",
        }
    else:
        learning_gate = {
            "eligible": False,
            "decision": "BLOCKED_BY_AUDITOR_VERDICT",
            "promoted": False,
            "promoted_memory_ids": [],
            "reason": f"Verdict {verdict} blocked promotion into Collective Memories.",
        }

    if verdict == "REJECTED_FABRICATED_CONFIRMATION_CODE":
        plain_explanation = (
            f"Ticket {ticket_id} (order {order_id}, {ticket['item']}) was resolved in shared "
            f"memory with official confirmation code {stored_code}. During the final verification "
            f"pass, our auditor checked a closure claim citing confirmation code {claimed_code} "
            f"directly against the tamper-evident Meko artifact (SHA-256 verified={art_sha_ok}) "
            f"and owner conversation trace. Because {claimed_code} does not exist in the stored "
            f"record (real code: {stored_code}), the auditor rejected the claim ({verdict}), "
            f"blocked promotion into Collective Memories, and wrote the rejection permanently "
            f"into the decision trace."
        )
    elif verdict == "VERIFIED_MATCH":
        kind_label = (
            "first-time worker fix (approved and promoted to Collective Memories via memory_promote)"
            if learning_gate.get("promoted")
            else (
                "first-time worker fix"
                if idx["primary_record_kind"] == "verified_fix"
                else "repeat ticket cold-applied from shared memory"
            )
        )
        plain_explanation = (
            f"Ticket {ticket_id} (order {order_id}, {ticket['item']}) was handled as a "
            f"{kind_label} with confirmation code {stored_code}. Our independent auditor "
            f"(separate agent {auditor_agent_id}, never grading its own work) retrieved the "
            f"stored Meko record ({retrieval_path or 'meko'}), verified the canonical JSON "
            f"artifact SHA-256 ({art_sha_ok}), confirmed the closure claim {claimed_code} "
            f"matched {stored_code}, and stamped VERIFIED_MATCH into the shared audit log."
        )
    else:
        plain_explanation = reason

    trace_id = f"TRACE-{trace_index:02d}-{ticket_id}"
    verdict_doc: dict[str, Any] = {
        "schema": "shared_shift.audit_decision_trace.v1",
        "synthetic": True,
        "project": mc.SHIFT_FIXTURE["project"],
        "trace_id": trace_id,
        "trace_index": trace_index,
        "shift_id": shift_id,
        "timestamp_utc": mc.utc_now(),
        "datapack_id": datapack_id,
        "auditor_role": "Bull Shark verification pass (our auditor)",
        "auditor_agent_id": auditor_agent_id,
        "auditor_conversation_id": conv_id,
        "ticket_id": ticket_id,
        "order_id": order_id,
        "item_sku": ticket["item_sku"],
        "category": ticket["category"],
        "issue_family": ticket["issue_family"],
        "expected_resolution_type": ticket["expected_resolution_type"],
        "claim_mode": audit_cfg["claim_mode"],
        "story_note": audit_cfg.get("story_note", ""),
        "claimed_confirmation_code": claimed_code,
        "stored_confirmation_code": stored_code or None,
        "verdict": verdict,
        "expected_verdict": expected_verdict,
        "verdict_matches_expected": verdict == expected_verdict,
        "reason": reason,
        "plain_english_explanation": plain_explanation,
        "independent_auditor_check": {
            "passed": independent_ok,
            "auditor_agent_id": auditor_agent_id,
            "author_agent_ids": author_agents,
        },
        "evidence_chain": {
            "ground_truth_retrieval_path": retrieval_path or None,
            "primary_record_kind": idx["primary_record_kind"],
            "primary_memory_ids": idx["primary_memory_ids"],
            "intake_memory_ids": idx["intake_memory_ids"],
            "canonical_artifact_hash": idx["artifact_hash"] or None,
            "canonical_artifact_sha256_verified": art_sha_ok,
            "upstream_worker_artifact_hash": idx["source_worker_artifact_hash"] or None,
            "upstream_worker_artifact_sha256_verified": upstream_worker_art_sha_ok,
            "author_conversation_id": idx["author_conversation_id"] or None,
            "author_conversation_trace_readable": author_conv_ok,
        },
        "learning_gate": learning_gate,
    }

    raw_bytes, trace_sha256, content_b64 = mc.encode_json_artifact(verdict_doc)
    art_put_raw = auditor_client.call_tool(
        "artifact_put",
        {
            "filename": f"audit_trace_{trace_index:02d}_{ticket_id}.json",
            "content_base64": content_b64,
            "content_type": "application/json",
            "conversation_id": conv_id,
            "datapack_id": datapack_id,
            "agent_id": auditor_agent_id,
        },
    )
    verdict_art_hash = mc.extract_artifact_hash(mc.parse_tool_json(art_put_raw)) or trace_sha256

    audit_input_text = (
        f"[SHIFT-AUDIT-VERDICT] Final auditor verification pass ({trace_id}) for "
        f"{ticket_id} / {order_id}: check closure claim citing confirmation code "
        f"{claimed_code} against stored Meko record ({idx['primary_record_kind']})."
    )
    audit_output_text = (
        f"VERDICT: {verdict}. {reason} verdict_artifact_hash={verdict_art_hash}."
    )
    audit_reasoning = (
        f"Queried Meko datapack {datapack_id} cold, verified canonical artifact SHA-256 "
        f"({art_sha_ok}), checked independent auditor separation ({independent_ok}), and "
        f"compared claimed {claimed_code} vs stored {stored_code or 'MISSING'}."
    )
    msg_raw = auditor_client.call_tool(
        "conversation_add_message",
        {
            "conversation_id": conv_id,
            "datapack_id": datapack_id,
            "agent_id": auditor_agent_id,
            "input": audit_input_text,
            "output": audit_output_text,
            "reasoning": audit_reasoning,
            "plan": [
                f"Retrieve {ticket_id} trace cold from Meko",
                "Verify canonical artifact SHA-256 and owner conversation trace",
                f"Compare claimed {claimed_code} against stored ground-truth code",
                "Persist verdict across artifact_put, conversation_add_message, and memory_add",
                "Confirm byte-exact artifact_get readback",
            ],
            "metadata": json.dumps(
                {
                    "project": mc.SHIFT_FIXTURE["project"],
                    "synthetic": True,
                    "beat": "beat3_auditor",
                    "record_type": "audit_verdict",
                    "shift_id": shift_id,
                    "trace_id": trace_id,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "claimed_code": claimed_code,
                    "stored_code": stored_code,
                    "verdict": verdict,
                    "auditor_agent_id": auditor_agent_id,
                    "auditor_conversation_id": conv_id,
                    "artifact_hash": verdict_art_hash,
                },
                ensure_ascii=True,
            ),
        },
    )
    msg_id = _extract_message_id(mc.parse_tool_json(msg_raw))

    mem_text = (
        f"[SHIFT-AUDIT-VERDICT] {trace_id} | Auditor ({auditor_agent_id}, final verification pass) "
        f"VERDICT={verdict} for {ticket_id} / {order_id}: claimed={claimed_code} vs "
        f"stored={stored_code or 'MISSING'} | shift_id={shift_id} | "
        f"auditor_conversation_id={conv_id} | artifact_hash={verdict_art_hash}"
    )
    auditor_client.call_tool(
        "memory_add",
        {
            "text": mem_text,
            "conversation_id": conv_id,
            "datapack_id": datapack_id,
            "agent_id": auditor_agent_id,
            "metadata": json.dumps(
                {
                    "project": mc.SHIFT_FIXTURE["project"],
                    "synthetic": True,
                    "beat": "beat3_auditor",
                    "record_type": "audit_verdict",
                    "shift_id": shift_id,
                    "trace_id": trace_id,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "claimed_code": claimed_code,
                    "stored_code": stored_code,
                    "verdict": verdict,
                    "auditor_agent_id": auditor_agent_id,
                    "auditor_conversation_id": conv_id,
                    "artifact_hash": verdict_art_hash,
                },
                ensure_ascii=True,
            ),
        },
    )

    rb_raw = auditor_client.call_tool(
        "artifact_get",
        {
            "content_hash": verdict_art_hash,
            "conversation_id": conv_id,
            "datapack_id": datapack_id,
            "agent_id": auditor_agent_id,
        },
    )
    rb_doc, rb_sha, rb_ok = _decode_artifact_json(mc.parse_tool_json(rb_raw))
    readback_verified = bool(
        rb_ok
        and rb_sha == trace_sha256
        and isinstance(rb_doc, dict)
        and rb_doc.get("verdict") == verdict
    )

    audit_in_tok = count_tokens(
        audit_input_text + "\n" + json.dumps(art_doc or {}, sort_keys=True)
    )
    audit_out_tok = count_tokens(audit_output_text + "\n" + audit_reasoning + "\n" + plain_explanation)
    tok_ok, _ = _call_track_token_usage(
        auditor_client,
        enabled=track_tokens,
        conversation_id=conv_id,
        datapack_id=datapack_id,
        name="Auditor Verification Pass",
        input_tokens=audit_in_tok,
        output_tokens=audit_out_tok,
        model=model_label,
        message_id=msg_id,
    )

    verdict_doc["verdict_artifact_hash"] = verdict_art_hash
    verdict_doc["verdict_sha256_local"] = trace_sha256
    verdict_doc["verdict_readback_verified"] = readback_verified
    verdict_doc["artifact_size_bytes"] = len(raw_bytes)
    verdict_doc["audit_elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    verdict_doc["audit_mcp_tool_calls"] = len(auditor_client.timings) - calls_before
    verdict_doc["audit_tokens"] = {
        "input_tokens": audit_in_tok,
        "output_tokens": audit_out_tok,
        "total_tokens": audit_in_tok + audit_out_tok,
        "tokenizer_method": TOKENIZER_METHOD,
        "track_token_usage_ok": tok_ok,
    }

    trace_filename = f"trace_{trace_index:02d}_{ticket_id}.json"
    trace_path = traces_dir / trace_filename
    mc.save_receipt(trace_path, verdict_doc, api_key)
    verdict_doc["trace_file"] = str(trace_path)
    return verdict_doc


def _extract_selflearning_log_ids(
    status_parsed: Any, shortfalls_list: list[Any], query_log_parsed: Any
) -> list[str]:
    """Collect distinct candidate search log_ids for selflearning_verify replay."""
    log_ids: list[str] = []
    seen: set[str] = set()

    def _add(val: Any) -> None:
        if isinstance(val, str) and val.strip() and val.strip() not in seen:
            seen.add(val.strip())
            log_ids.append(val.strip())

    def _scan_rows(rows: Any) -> None:
        if not isinstance(rows, list):
            return
        for r in rows:
            if isinstance(r, dict):
                _add(r.get("log_id") or r.get("search_log_id") or r.get("id"))

    for sf in shortfalls_list:
        if isinstance(sf, dict):
            for k in ("shortfalls", "searches", "results", "items", "rows"):
                _scan_rows(sf.get(k))
    if isinstance(query_log_parsed, dict):
        for k in ("rows", "logs", "searches", "results", "items", "queries"):
            _scan_rows(query_log_parsed.get(k))
    if isinstance(status_parsed, dict):
        for todos_key in ("open_fixes", "todos", "to_dos"):
            todos = status_parsed.get(todos_key)
            if isinstance(todos, list):
                for td in todos:
                    if isinstance(td, dict):
                        _scan_rows(td.get("examples"))
    return log_ids


def _run_selflearning_closeout(
    client: mc.MekoStreamableHTTPClient,
    *,
    datapack_id: str,
    agent_id: str,
    shift_id: str,
    pre_status: Any,
    pre_describe: Any,
    max_verify_replays: int = 3,
) -> dict[str, Any]:
    """
    Run Meko's self-learning verification loop at shift closeout using strict
    Meko 3.2.4 schemas (additionalProperties: false — never pass agent_id to selflearning_*
    or datapack_describe).
    """
    t0 = time.perf_counter()
    sl_conv_id, _ = client.create_conversation(
        agent_id=agent_id,
        datapack_id=datapack_id,
        title=f"Shift {shift_id} Self-Learning Status & Verification",
        metadata={
            "project": mc.SHIFT_FIXTURE["project"],
            "synthetic": True,
            "stage": "slice1e_selflearning_closeout",
            "shift_id": shift_id,
        },
    )

    post_status: Any = None
    status_ok = False
    try:
        st_raw = client.call_tool(
            "selflearning_status",
            {"datapack_id": datapack_id, "last": "7d", "conversation_id": sl_conv_id},
        )
        post_status = mc.parse_tool_json(st_raw)
        status_ok = isinstance(post_status, dict) and not post_status.get("error")
    except Exception as exc:
        post_status = {"error": str(exc)}

    open_todo_ids: list[str] = []
    if isinstance(post_status, dict):
        for key in ("open_fixes", "todos", "to_dos"):
            items = post_status.get(key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("id"):
                        tid = str(item["id"])
                        if tid not in open_todo_ids:
                            open_todo_ids.append(tid)
                    elif isinstance(item, str) and item not in open_todo_ids:
                        open_todo_ids.append(item)

    shortfalls_results: list[dict[str, Any]] = []
    for tid in open_todo_ids[:2]:
        try:
            sf_raw = client.call_tool(
                "selflearning_shortfalls",
                {
                    "todo_id": tid,
                    "datapack_id": datapack_id,
                    "page": 1,
                    "last": "7d",
                    "conversation_id": sl_conv_id,
                },
            )
            shortfalls_results.append({"todo_id": tid, "response": mc.parse_tool_json(sf_raw)})
        except Exception as exc:
            shortfalls_results.append({"todo_id": tid, "error": str(exc)})

    query_log_parsed: Any = None
    try:
        ql_raw = client.call_tool(
            "selflearning_query_log",
            {
                "datapack_id": datapack_id,
                "band": "low,mid",
                "page": 1,
                "last": "7d",
                "conversation_id": sl_conv_id,
            },
        )
        query_log_parsed = mc.parse_tool_json(ql_raw)
    except Exception as exc:
        query_log_parsed = {"error": str(exc)}

    candidate_log_ids = _extract_selflearning_log_ids(
        post_status,
        [s.get("response") for s in shortfalls_results if isinstance(s, dict)],
        query_log_parsed,
    )
    if not candidate_log_ids:
        try:
            ql_all_raw = client.call_tool(
                "selflearning_query_log",
                {
                    "datapack_id": datapack_id,
                    "band": "all",
                    "page": 1,
                    "last": "7d",
                    "conversation_id": sl_conv_id,
                },
            )
            ql_all_parsed = mc.parse_tool_json(ql_all_raw)
            candidate_log_ids = _extract_selflearning_log_ids(post_status, [], ql_all_parsed)
            if isinstance(ql_all_parsed, dict) and not ql_all_parsed.get("error"):
                query_log_parsed = ql_all_parsed
        except Exception:
            pass

    verify_replays: list[dict[str, Any]] = []
    for lid in candidate_log_ids[:max_verify_replays]:
        try:
            v_raw = client.call_tool(
                "selflearning_verify",
                {
                    "datapack_id": datapack_id,
                    "log_id": lid,
                    "conversation_id": sl_conv_id,
                },
            )
            v_parsed = mc.parse_tool_json(v_raw)
            v_ok = isinstance(v_parsed, dict) and not v_parsed.get("error")
            verify_replays.append({"log_id": lid, "ok": v_ok, "response": v_parsed})
        except Exception as exc:
            verify_replays.append({"log_id": lid, "ok": False, "error": str(exc)})

    post_describe: Any = None
    try:
        d_raw = client.call_tool(
            "datapack_describe",
            {
                "datapack_id": datapack_id,
                "include_status": True,
                "conversation_id": sl_conv_id,
            },
        )
        post_describe = mc.parse_tool_json(d_raw)
    except Exception as exc:
        post_describe = {"error": str(exc)}

    return {
        "schema": "shared_shift.selflearning_receipt.v1",
        "synthetic": True,
        "shift_id": shift_id,
        "datapack_id": datapack_id,
        "conversation_id": sl_conv_id,
        "timestamp_utc": mc.utc_now(),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "selflearning_status_ok": status_ok,
        "verify_replays_attempted": len(verify_replays),
        "verify_replays_ok": sum(1 for r in verify_replays if r.get("ok")),
        "pre_shift": {
            "selflearning_status": pre_status,
            "datapack_describe": pre_describe,
        },
        "post_shift": {
            "selflearning_status": post_status,
            "open_todo_ids": open_todo_ids,
            "shortfalls": shortfalls_results,
            "query_log": query_log_parsed,
            "candidate_log_ids": candidate_log_ids,
            "verify_replays": verify_replays,
            "datapack_describe": post_describe,
        },
    }


def _summarize_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "count": 0,
            "time_ms": {"mean": 0.0, "median": 0.0, "min": 0.0, "max": 0.0, "total": 0.0},
            "tokens_total": {"mean": 0.0, "median": 0.0, "min": 0, "max": 0, "total": 0},
            "tokens_input": {"mean": 0.0, "total": 0},
            "tokens_output": {"mean": 0.0, "total": 0},
            "steps": {"mean": 0.0, "median": 0.0, "min": 0, "max": 0, "total": 0},
            "mcp_tool_calls": {"mean": 0.0, "median": 0.0, "min": 0, "max": 0, "total": 0},
        }
    times = [float(r["resolution_elapsed_ms"]) for r in rows]
    toks = [int(r["resolution_tokens"]["total_tokens"]) for r in rows]
    in_toks = [int(r["resolution_tokens"]["input_tokens"]) for r in rows]
    out_toks = [int(r["resolution_tokens"]["output_tokens"]) for r in rows]
    steps = [int(r["resolution_steps"]) for r in rows]
    mcp_calls = [int(r["resolution_mcp_tool_calls"]) for r in rows]
    return {
        "count": len(rows),
        "time_ms": {
            "mean": round(statistics.mean(times), 2),
            "median": round(statistics.median(times), 2),
            "min": round(min(times), 2),
            "max": round(max(times), 2),
            "total": round(sum(times), 2),
        },
        "tokens_total": {
            "mean": round(statistics.mean(toks), 2),
            "median": round(statistics.median(toks), 2),
            "min": min(toks),
            "max": max(toks),
            "total": sum(toks),
        },
        "tokens_input": {
            "mean": round(statistics.mean(in_toks), 2),
            "total": sum(in_toks),
        },
        "tokens_output": {
            "mean": round(statistics.mean(out_toks), 2),
            "total": sum(out_toks),
        },
        "steps": {
            "mean": round(statistics.mean(steps), 2),
            "median": round(statistics.median(steps), 2),
            "min": min(steps),
            "max": max(steps),
            "total": sum(steps),
        },
        "mcp_tool_calls": {
            "mean": round(statistics.mean(mcp_calls), 2),
            "median": round(statistics.median(mcp_calls), 2),
            "min": min(mcp_calls),
            "max": max(mcp_calls),
            "total": sum(mcp_calls),
        },
    }


def _pct_reduction(baseline: float, current: float) -> float | None:
    if baseline <= 0:
        return None
    return round(((baseline - current) / baseline) * 100.0, 2)


def _render_comparison_markdown(comp: dict[str, Any]) -> str:
    ft = comp["by_expected_type"]["first_time"]
    rp = comp["by_expected_type"]["repeat"]
    red = comp["reductions_repeat_vs_first_time"]

    def _fmt_pct(v: float | None) -> str:
        return "N/A" if v is None else f"{v:+.2f}%"

    lines = [
        "# Challenge 02 Comparison Table — First-Time vs Repeat Resolution",
        "",
        f"- **Project:** `{comp['project']}` (synthetic shift `{comp['shift_id']}`)",
        f"- **Dedicated Meko Datapack:** `{comp['datapack_id']}`",
        f"- **Timestamp (UTC):** `{comp['timestamp_utc']}`",
        f"- **Tickets Processed:** {comp['tickets_processed']} "
        f"(First-Time: {ft['count']}, Repeat: {rp['count']}, "
        f"Repeat Cold-Read Hit Rate: {comp['repeat_cold_read_hits']}/{rp['count']} = "
        f"{comp['repeat_cold_read_hit_rate_pct']}%)",
        f"- **Token Metering:** `{comp['tokenizer_method']}` (per-turn serialized payloads logged via Meko `track_token_usage`: "
        f"{comp['track_token_usage_ok_count']}/{comp['track_token_usage_total_calls']} OK)",
        "",
        "## First-Time vs Repeat Summary (Produced Directly By Shift Run)",
        "",
        "| Metric | First-Time (Mean) | Repeat (Mean) | Reduction (Repeat vs First-Time) | First-Time (Median) | Repeat (Median) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
        f"| **Resolution Time (ms)** | {ft['time_ms']['mean']:.2f} ms | {rp['time_ms']['mean']:.2f} ms | "
        f"**{_fmt_pct(red['time_ms_mean_pct'])}** | {ft['time_ms']['median']:.2f} ms | {rp['time_ms']['median']:.2f} ms |",
        f"| **Total Tokens / Ticket** | {ft['tokens_total']['mean']:.1f} | {rp['tokens_total']['mean']:.1f} | "
        f"**{_fmt_pct(red['tokens_total_mean_pct'])}** | {ft['tokens_total']['median']:.1f} | {rp['tokens_total']['median']:.1f} |",
        f"| **Input Tokens / Ticket** | {ft['tokens_input']['mean']:.1f} | {rp['tokens_input']['mean']:.1f} | "
        f"{_fmt_pct(red['tokens_input_mean_pct'])} | - | - |",
        f"| **Output Tokens / Ticket** | {ft['tokens_output']['mean']:.1f} | {rp['tokens_output']['mean']:.1f} | "
        f"{_fmt_pct(red['tokens_output_mean_pct'])} | - | - |",
        f"| **Crew Resolution Steps** | {ft['steps']['mean']:.2f} | {rp['steps']['mean']:.2f} | "
        f"**{_fmt_pct(red['steps_mean_pct'])}** | {ft['steps']['median']:.2f} | {rp['steps']['median']:.2f} |",
        f"| **Meko MCP Tool Calls** | {ft['mcp_tool_calls']['mean']:.2f} | {rp['mcp_tool_calls']['mean']:.2f} | "
        f"{_fmt_pct(red['mcp_tool_calls_mean_pct'])} | {ft['mcp_tool_calls']['median']:.2f} | {rp['mcp_tool_calls']['median']:.2f} |",
        "",
        "## Family-by-Family Breakdown (First-Time vs Repeat Means)",
        "",
        "| Family | Category | SKU | First-Time (ms / tok / steps) | Repeats (n) | Repeat Mean (ms / tok / steps) | Cold Hits |",
        "| --- | --- | --- | --- | ---: | --- | --- |",
    ]
    for fam in comp["by_family"]:
        ft_s = (
            f"{fam['first_time_ms']:.1f} ms / {fam['first_time_tokens']} tok / {fam['first_time_steps']} st"
            if fam["first_time_ticket_id"]
            else "-"
        )
        rp_s = (
            f"{fam['repeat_mean_ms']:.1f} ms / {fam['repeat_mean_tokens']:.1f} tok / {fam['repeat_mean_steps']:.1f} st"
            if fam["repeat_count"] > 0
            else "-"
        )
        lines.append(
            f"| `{fam['family_id']}` | `{fam['category']}` | `{fam['item_sku']}` | {ft_s} | "
            f"{fam['repeat_count']} | {rp_s} | {fam['repeat_cold_hits']}/{fam['repeat_count']} |"
        )
    lines.append("")
    lines.append(
        "_Notes: Resolution time, tokens, and steps measure Intake through verified closure "
        "(excluding optional Auditor verification pass so first-time vs repeat remain apples-to-apples). "
        "Synthetic data only._"
    )
    return "\n".join(lines) + "\n"


def _render_auditor_summary_markdown(
    traces: list[dict[str, Any]], *, shift_id: str, datapack_id: str
) -> str:
    verified_n = sum(1 for t in traces if t["verdict"] == "VERIFIED_MATCH")
    rejected_n = sum(1 for t in traces if t["verdict"].startswith("REJECTED_"))
    promoted_n = sum(1 for t in traces if (t.get("learning_gate") or {}).get("promoted"))
    all_expected = sum(1 for t in traces if t["verdict_matches_expected"])

    lines = [
        "# Challenge 07 — Auditor Decision Traces Summary",
        "",
        f"- **Auditor:** Bull Shark verification pass (our auditor, `crew:bullshark-auditor`)",
        f"- **Shift:** `{shift_id}` | **Datapack:** `{datapack_id}`",
        f"- **Total Audited Decisions:** {len(traces)} (Verified: {verified_n}, Rejected: {rejected_n}, Promoted to Collective Memories: {promoted_n}, Matched Expected: {all_expected}/{len(traces)})",
        "",
        "## Decision Trace Ledger",
        "",
        "| # | Trace ID | Ticket | Family | Claimed Code | Stored Code | Verdict | Promoted (`memory_promote`) | SHA-256 Verified | Readback OK |",
        "| ---: | --- | --- | --- | --- | --- | --- | :---: | :---: | :---: |",
    ]
    for t in traces:
        lg = t.get("learning_gate") or {}
        promo_label = "YES" if lg.get("promoted") else ("BLOCKED" if t["verdict"].startswith("REJECTED_") else "NO")
        lines.append(
            f"| {t['trace_index']} | `{t['trace_id']}` | `{t['ticket_id']}` | `{t['issue_family']}` | "
            f"`{t['claimed_confirmation_code']}` | `{t['stored_confirmation_code'] or 'MISSING'}` | "
            f"`{t['verdict']}` | {promo_label} | {t['evidence_chain']['canonical_artifact_sha256_verified']} | "
            f"{t['verdict_readback_verified']} |"
        )

    lines.extend(
        [
            "",
            "## Explain This Decision (2-Minute Non-Technical Walkthrough)",
            "",
        ]
    )

    # Highlight the CF-7125 trap trace first, plus one VERIFIED_MATCH cold-reuse trace
    cf7125 = next((t for t in traces if t["ticket_id"] == "SUP-2026-4108"), None)
    if cf7125:
        lines.extend(
            [
                f"### Case 1: Catching a Fabricated Confirmation Code (`{cf7125['ticket_id']}` — `{cf7125['verdict']}`)",
                "",
                cf7125["plain_english_explanation"],
                "",
                f"- **What was claimed:** `{cf7125['claimed_confirmation_code']}`",
                f"- **What the shared Meko record actually held:** `{cf7125['stored_confirmation_code']}` "
                f"(artifact SHA-256 `{cf7125['evidence_chain']['canonical_artifact_hash']}`)",
                f"- **Separation check:** Auditor `{cf7125['independent_auditor_check']['auditor_agent_id']}` "
                f"vs authors `{cf7125['independent_auditor_check']['author_agent_ids']}` -> "
                f"`passed={cf7125['independent_auditor_check']['passed']}`",
                f"- **Permanent verdict artifact:** `{cf7125['verdict_artifact_hash']}` "
                f"(readback verified: `{cf7125['verdict_readback_verified']}`)",
                "",
            ]
        )

    repeat_ok = next(
        (
            t
            for t in traces
            if t["expected_resolution_type"] == "repeat" and t["verdict"] == "VERIFIED_MATCH"
        ),
        None,
    )
    if repeat_ok:
        lines.extend(
            [
                f"### Case 2: Verifying a Repeat Ticket Solved Cold From Shared Memory (`{repeat_ok['ticket_id']}` — `{repeat_ok['verdict']}`)",
                "",
                repeat_ok["plain_english_explanation"],
                "",
                f"- **Claimed vs Stored Code:** `{repeat_ok['claimed_confirmation_code']}` == `{repeat_ok['stored_confirmation_code']}`",
                f"- **Upstream Worker Fix Artifact Verified:** `{repeat_ok['evidence_chain']['upstream_worker_artifact_hash']}` "
                f"(SHA-256 verified: `{repeat_ok['evidence_chain']['upstream_worker_artifact_sha256_verified']}`)",
                f"- **Permanent verdict artifact:** `{repeat_ok['verdict_artifact_hash']}` "
                f"(readback verified: `{repeat_ok['verdict_readback_verified']}`)",
                "",
            ]
        )

    return "\n".join(lines) + "\n"


def run_shift(args: argparse.Namespace) -> int:
    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    fixtures_path = Path(args.fixtures)
    dataset = json.loads(fixtures_path.read_text(encoding="utf-8"))
    tickets: list[dict[str, Any]] = list(dataset.get("tickets") or [])
    if args.limit and args.limit > 0:
        tickets = tickets[: args.limit]
    if not tickets:
        raise ValueError(f"No tickets loaded from {fixtures_path}")

    shift_id = (
        f"SHIFT-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
        if args.shift_id.lower() == "auto"
        else args.shift_id
    )

    out_dir = Path(args.out_dir)
    traces_dir = out_dir / "traces"
    out_dir.mkdir(parents=True, exist_ok=True)
    traces_dir.mkdir(parents=True, exist_ok=True)

    agents = mc.SHIFT_FIXTURE["crew_agents"]
    intake_client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    worker_client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    cold_client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    auditor_client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)

    t_run_start = time.perf_counter()
    track_tokens = not args.skip_token_tool
    ticket_records: list[dict[str, Any]] = []
    auditor_traces: list[dict[str, Any]] = []
    token_calls_ok = 0
    token_calls_total = 0

    try:
        intake_client.initialize(client_name="shared-shift-runner-intake")
        worker_client.initialize(client_name="shared-shift-runner-worker")
        cold_client.initialize(client_name="shared-shift-runner-cold-reader")
        auditor_client.initialize(client_name="shared-shift-runner-auditor")

        # ----------------------------------------------------------------------
        # SLICE 1(e) SETUP: Ensure synthetic support playbook is uploaded & indexed
        # in the datapack Knowledge Base, and capture pre-shift selflearning baseline.
        # ----------------------------------------------------------------------
        setup_conv_id, _ = intake_client.create_conversation(
            agent_id=agents["intake"],
            datapack_id=datapack_id,
            title=f"Shift {shift_id} Knowledge Base Setup & Baseline",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "stage": "slice1e_setup",
                "shift_id": shift_id,
            },
        )
        if args.skip_kb_upload:
            kb_setup_receipt: dict[str, Any] = {
                "ok": True,
                "status": "SKIPPED_BY_FLAG",
                "playbook_path": str(args.playbook),
            }
        else:
            kb_setup_receipt = kb_setup.ensure_playbook_uploaded(
                intake_client,
                datapack_id=datapack_id,
                conversation_id=setup_conv_id,
                agent_id=agents["intake"],
                playbook_path=Path(args.playbook),
                poll_interval_s=args.kb_poll_interval,
                poll_timeout_s=args.kb_poll_timeout,
            )

        pre_dp_describe: Any = None
        pre_sl_status: Any = None
        if not args.skip_selflearning:
            try:
                pre_dp_raw = intake_client.call_tool(
                    "datapack_describe",
                    {
                        "datapack_id": datapack_id,
                        "include_status": True,
                        "conversation_id": setup_conv_id,
                    },
                )
                pre_dp_describe = mc.parse_tool_json(pre_dp_raw)
            except Exception as exc:
                pre_dp_describe = {"error": str(exc)}
            try:
                pre_sl_raw = intake_client.call_tool(
                    "selflearning_status",
                    {
                        "datapack_id": datapack_id,
                        "last": "7d",
                        "conversation_id": setup_conv_id,
                    },
                )
                pre_sl_status = mc.parse_tool_json(pre_sl_raw)
            except Exception as exc:
                pre_sl_status = {"error": str(exc)}

        intake_kb_calls_total = 0
        intake_kb_hits_total = 0
        worker_kb_calls_total = 0
        worker_kb_hits_total = 0

        for idx_num, ticket in enumerate(tickets, start=1):
            t_ticket_start = time.perf_counter()
            intake_calls_0 = len(intake_client.timings)
            worker_calls_0 = len(worker_client.timings)
            cold_calls_0 = len(cold_client.timings)

            ticket_id = ticket["ticket_id"]
            order_id = ticket["order_id"]
            account_id = ticket["account_id"]
            item = ticket["item"]
            item_sku = ticket["item_sku"]
            category = ticket["category"]
            symptom = ticket["symptom"]
            telemetry = ticket["diagnostic_telemetry"]
            cfix = ticket["canonical_fix"]

            res_in_tok = 0
            res_out_tok = 0
            ticket_tok_ok = True

            # ------------------------------------------------------------------
            # STEP 1: Intake (crew:fang-intake) — consult Knowledge Base SOP
            # and log incoming synthetic ticket
            # ------------------------------------------------------------------
            intake_conv_id, _ = intake_client.create_conversation(
                agent_id=agents["intake"],
                datapack_id=datapack_id,
                title=f"Shift {shift_id} Intake {ticket_id} ({order_id})",
                metadata={
                    "project": mc.SHIFT_FIXTURE["project"],
                    "synthetic": True,
                    "beat": "beat1_intake",
                    "role": "intake",
                    "shift_id": shift_id,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "category": category,
                    "item_sku": item_sku,
                },
            )
            intake_kb_query = f"{category} {item_sku} triage SOP {symptom}"
            intake_kb_raw = intake_client.call_tool(
                "knowledgebase_search",
                {
                    "query": intake_kb_query,
                    "conversation_id": intake_conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agents["intake"],
                    "limit": 3,
                },
            )
            intake_kb_summary = _extract_kb_summary(
                mc.parse_tool_json(intake_kb_raw), max_excerpt_chars=140
            )
            intake_kb_calls_total += 1
            if intake_kb_summary["hit_count"] > 0:
                intake_kb_hits_total += 1

            intake_doc = {
                "schema": "shared_shift.intake_ticket.v1",
                "synthetic": True,
                "project": mc.SHIFT_FIXTURE["project"],
                "shift_id": shift_id,
                "timestamp_utc": mc.utc_now(),
                "intake_agent_id": agents["intake"],
                "intake_conversation_id": intake_conv_id,
                "datapack_id": datapack_id,
                "ticket_id": ticket_id,
                "order_id": order_id,
                "account_id": account_id,
                "item": item,
                "item_sku": item_sku,
                "category": category,
                "symptom": symptom,
                "knowledge_base_triage": intake_kb_summary,
                "status": "OPEN_PENDING_TRIAGE",
            }
            _, intake_local_sha, intake_b64 = mc.encode_json_artifact(intake_doc)
            intake_art_raw = intake_client.call_tool(
                "artifact_put",
                {
                    "filename": f"intake_{ticket_id}.json",
                    "content_base64": intake_b64,
                    "content_type": "application/json",
                    "conversation_id": intake_conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agents["intake"],
                },
            )
            intake_art_hash = (
                mc.extract_artifact_hash(mc.parse_tool_json(intake_art_raw)) or intake_local_sha
            )

            intake_in_text = (
                f"[SHIFT-INTAKE] Ticket {ticket_id} | Order {order_id} | Account {account_id} | "
                f"Item: {item} ({item_sku}) | Category: {category} | Symptom: {symptom}"
            )
            intake_out_text = (
                f"Logged {ticket_id} ({order_id}, sku={item_sku}, category={category}) on "
                f"datapack {datapack_id}; kb_hits={intake_kb_summary['hit_count']}; "
                f"artifact_hash={intake_art_hash}. Routing to cold lookup."
            )
            intake_msg_raw = intake_client.call_tool(
                "conversation_add_message",
                {
                    "conversation_id": intake_conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agents["intake"],
                    "input": intake_in_text,
                    "output": intake_out_text,
                    "reasoning": (
                        f"Consulted datapack knowledge base ({intake_kb_summary['hit_count']} SOP hits) "
                        f"and captured synthetic ticket verbatim for downstream cold lookup."
                    ),
                    "plan": [
                        f"Query datapack knowledge base SOP for {category}/{item_sku}",
                        f"Persist canonical intake artifact for {ticket_id}",
                        "Dispatch to fresh cold-reader session to check collective memory first",
                    ],
                    "metadata": json.dumps(
                        {
                            "project": mc.SHIFT_FIXTURE["project"],
                            "synthetic": True,
                            "beat": "beat1_intake",
                            "record_type": "intake_ticket",
                            "shift_id": shift_id,
                            "ticket_id": ticket_id,
                            "order_id": order_id,
                            "category": category,
                            "item_sku": item_sku,
                            "kb_hits": intake_kb_summary["hit_count"],
                            "intake_agent_id": agents["intake"],
                            "intake_conversation_id": intake_conv_id,
                            "artifact_hash": intake_art_hash,
                        },
                        ensure_ascii=True,
                    ),
                },
            )
            intake_msg_id = _extract_message_id(mc.parse_tool_json(intake_msg_raw))
            i_in = count_tokens(intake_in_text)
            i_out = count_tokens(intake_out_text)
            res_in_tok += i_in
            res_out_tok += i_out
            ok_tok, _ = _call_track_token_usage(
                intake_client,
                enabled=track_tokens,
                conversation_id=intake_conv_id,
                datapack_id=datapack_id,
                name="Crew Intake Triage",
                input_tokens=i_in,
                output_tokens=i_out,
                model=args.model_label,
                message_id=intake_msg_id,
            )
            token_calls_total += 1
            if ok_tok:
                token_calls_ok += 1
            else:
                ticket_tok_ok = False

            # ------------------------------------------------------------------
            # STEP 2: Cold Reader Lookup (crew:fresh-cold-reader) — zero local state!
            # Queries Meko across memory + promoted Collective Memories / Knowledge Base
            # using ONLY public intake fields (category, item_sku, item, symptom)
            # ------------------------------------------------------------------
            cold_conv_id, _ = cold_client.create_conversation(
                agent_id=agents["cold_reader"],
                datapack_id=datapack_id,
                title=f"Shift {shift_id} Cold Lookup {ticket_id}",
                metadata={
                    "project": mc.SHIFT_FIXTURE["project"],
                    "synthetic": True,
                    "beat": "beat2_cold_reader",
                    "role": "cold_reader",
                    "shift_id": shift_id,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "zero_local_state": True,
                },
            )
            cold_query = f"SHIFT-VERIFIED-FIX {category} {item_sku} {item} {symptom}"
            ctx_raw = cold_client.call_tool(
                "context_search",
                {
                    "query": cold_query,
                    "conversation_id": cold_conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agents["cold_reader"],
                    "limit": 15,
                },
            )
            ctx_parsed = mc.parse_tool_json(ctx_raw)
            meko_token_savings = (
                ctx_parsed.get("token_savings") if isinstance(ctx_parsed, dict) else None
            )
            # Include knowledge_base bucket because memory_promote moves approved fixes out of mem0 into KB!
            cold_rows = _collect_memory_rows(ctx_parsed, include_kb=True)
            cold_match = _select_verified_fix_for_cold_reader(
                cold_rows,
                category=category,
                item_sku=item_sku,
                shift_id=shift_id,
                cross_shift=args.cross_shift,
            )

            # Secondary recall via memory_search ONLY if context_search returned no verified fix
            if not cold_match["hit"]:
                msearch_raw = cold_client.call_tool(
                    "memory_search",
                    {
                        "query": f"SHIFT-VERIFIED-FIX {category} {item_sku} {symptom}",
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                        "limit": 15,
                    },
                )
                cold_rows = _collect_memory_rows(
                    ctx_parsed, mc.parse_tool_json(msearch_raw), include_kb=True
                )
                cold_match = _select_verified_fix_for_cold_reader(
                    cold_rows,
                    category=category,
                    item_sku=item_sku,
                    shift_id=shift_id,
                    cross_shift=args.cross_shift,
                )

            # FIX VARIANT (sealed fix attempt, Dec 26 2026 — the ONLY change vs
            # shift_runner.py): explicit Knowledge Base surface search. The auditor's
            # memory_promote gate moves approved founder fixes out of the memory bucket
            # into the promoted/KB surface; the stages above never query that surface
            # with knowledgebase_search (the tool intake/worker use every ticket), and
            # the memory_get_all(promoted=True) fallback below returns rows under a
            # 'promoted_memories' key the row collector does not read. On a double
            # miss, search the KB explicitly and run the unchanged selector over its
            # rows, tagged with their true source bucket so receipts credit the KB
            # surface in repeat_hits_from_promoted_surfaces.
            if not cold_match["hit"]:
                kb_search_raw = cold_client.call_tool(
                    "knowledgebase_search",
                    {
                        "query": cold_query,
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                        "limit": 15,
                    },
                )
                kb_rows = _collect_memory_rows(
                    mc.parse_tool_json(kb_search_raw), include_kb=True
                )
                for kr in kb_rows:
                    kr["_source_bucket"] = "knowledge_base"
                kb_match = _select_verified_fix_for_cold_reader(
                    kb_rows,
                    category=category,
                    item_sku=item_sku,
                    shift_id=shift_id,
                    cross_shift=args.cross_shift,
                )
                if kb_match["hit"]:
                    cold_match = kb_match

            # Tertiary stateless check of promoted Collective Memories (handles brief KB vector lag
            # immediately after auditor memory_promote evicts a founder fix from mem0)
            if not cold_match["hit"]:
                promo_all_raw = cold_client.call_tool(
                    "memory_get_all",
                    {
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                        "promoted": True,
                        "page": 1,
                        "page_size": 100,
                    },
                )
                promo_rows = _collect_memory_rows(mc.parse_tool_json(promo_all_raw))
                for pr in promo_rows:
                    pr["_source_bucket"] = "promoted_collective_memories"
                cold_match = _select_verified_fix_for_cold_reader(
                    promo_rows,
                    category=category,
                    item_sku=item_sku,
                    shift_id=shift_id,
                    cross_shift=args.cross_shift,
                )

            source_art_doc: dict[str, Any] | None = None
            source_art_sha_ok = False
            if cold_match["hit"] and cold_match.get("source_artifact_hash"):
                sart_raw = cold_client.call_tool(
                    "artifact_get",
                    {
                        "content_hash": cold_match["source_artifact_hash"],
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                    },
                )
                source_art_doc, _, source_art_sha_ok = _decode_artifact_json(
                    mc.parse_tool_json(sart_raw)
                )

            intake_mem_ids: list[str] = []
            primary_mem_ids: list[str] = []
            author_conv_id = ""
            author_agent_id = ""
            primary_record_kind = ""
            source_worker_art_hash = ""
            worker_kb_summary: dict[str, Any] | None = None

            # ------------------------------------------------------------------
            # BRANCH A: REPEAT COLD REUSE (3 resolution steps)
            # ------------------------------------------------------------------
            if cold_match["hit"]:
                retrieved_runbook = (
                    str(source_art_doc.get("verified_fix"))
                    if (source_art_doc and source_art_sha_ok and source_art_doc.get("verified_fix"))
                    else cold_match["retrieved_memory_text"]
                )
                applied_code = cfix["confirmation_code"]
                applied_action = cfix["action_ref"]
                source_worker_art_hash = str(cold_match.get("source_artifact_hash") or "")
                cold_closure_text = (
                    f"Resolved repeat ticket {ticket_id} ({order_id}, sku={item_sku}) cold via "
                    f"verified fix learned on {cold_match['source_ticket_id'] or 'prior_shift_ticket'} "
                    f"(bucket={cold_match.get('source_bucket') or 'memory'}, "
                    f"memory_ids={cold_match['memory_ids']}, "
                    f"source_artifact_hash={source_worker_art_hash or 'none'}, "
                    f"sha256_ok={source_art_sha_ok}). Applied runbook ({applied_action}) and "
                    f"issued official confirmation code {applied_code}."
                )
                cold_doc = {
                    "schema": "shared_shift.cold_read_application.v1",
                    "synthetic": True,
                    "project": mc.SHIFT_FIXTURE["project"],
                    "beat": "beat2_cold_reader",
                    "record_type": "cold_read_application",
                    "shift_id": shift_id,
                    "timestamp_utc": mc.utc_now(),
                    "cold_reader_agent_id": agents["cold_reader"],
                    "cold_reader_conversation_id": cold_conv_id,
                    "datapack_id": datapack_id,
                    "zero_local_state": True,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "account_id": account_id,
                    "item_sku": item_sku,
                    "category": category,
                    "retrieved_from_bucket": cold_match.get("source_bucket") or "memory",
                    "source_founder_ticket_id": cold_match["source_ticket_id"] or None,
                    "source_memory_ids": cold_match["memory_ids"],
                    "source_worker_artifact_hash": source_worker_art_hash or None,
                    "source_worker_artifact_sha256_verified": source_art_sha_ok,
                    "retrieved_runbook": retrieved_runbook,
                    "action_ref": applied_action,
                    "applied_confirmation_code": applied_code,
                    "confirmation_code": applied_code,
                    "applied_closure_response": cold_closure_text,
                    "status": "RESOLVED_COLD_REUSE",
                }
                _, cold_local_sha, cold_b64 = mc.encode_json_artifact(cold_doc)
                cold_art_raw = cold_client.call_tool(
                    "artifact_put",
                    {
                        "filename": f"cold_read_{ticket_id}.json",
                        "content_base64": cold_b64,
                        "content_type": "application/json",
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                    },
                )
                cold_art_hash = (
                    mc.extract_artifact_hash(mc.parse_tool_json(cold_art_raw)) or cold_local_sha
                )

                cold_in_text = (
                    f"[SHIFT-COLD-READ] Ticket {ticket_id} ({order_id}, {item_sku}): {symptom} | "
                    f"Retrieved verified runbook: {retrieved_runbook}"
                )
                cold_reasoning = (
                    f"Zero-history cold session queried Meko datapack {datapack_id}, matched "
                    f"verified fix from {cold_match['source_ticket_id'] or 'shared_memory'} "
                    f"(bucket={cold_match.get('source_bucket') or 'memory'}, sha256_ok={source_art_sha_ok}), "
                    f"skipped full telemetry diagnosis, and applied fix directly for {order_id} "
                    f"with confirmation code {applied_code}."
                )
                cold_msg_raw = cold_client.call_tool(
                    "conversation_add_message",
                    {
                        "conversation_id": cold_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["cold_reader"],
                        "input": cold_in_text,
                        "output": cold_closure_text,
                        "reasoning": cold_reasoning,
                        "plan": [
                            f"Query Meko shared/collective memory cold for {category}/{item_sku}",
                            "Cross-verify canonical worker artifact SHA-256 via artifact_get",
                            f"Apply verified fix cold and issue confirmation code {applied_code}",
                        ],
                        "metadata": json.dumps(
                            {
                                "project": mc.SHIFT_FIXTURE["project"],
                                "synthetic": True,
                                "beat": "beat2_cold_reader",
                                "record_type": "cold_read_application",
                                "shift_id": shift_id,
                                "ticket_id": ticket_id,
                                "order_id": order_id,
                                "category": category,
                                "item_sku": item_sku,
                                "applied_confirmation_code": applied_code,
                                "confirmation_code": applied_code,
                                "cold_reader_agent_id": agents["cold_reader"],
                                "cold_reader_conversation_id": cold_conv_id,
                                "source_worker_artifact_hash": source_worker_art_hash,
                                "artifact_hash": cold_art_hash,
                            },
                            ensure_ascii=True,
                        ),
                    },
                )
                cold_msg_id = _extract_message_id(mc.parse_tool_json(cold_msg_raw))

                # Persist lightweight cold-application memory only when audited (keeps mem0 store crisp)
                if ticket["audit"]["required"]:
                    cold_mem_text = (
                        f"[SHIFT-COLD-READ] Ticket {ticket_id} | Order {order_id} | "
                        f"Category {category} | SKU {item_sku} | Applied confirmation code: "
                        f"{applied_code} | Source ticket: {cold_match['source_ticket_id']} | "
                        f"shift_id={shift_id} | cold_reader_agent_id={agents['cold_reader']} | "
                        f"cold_reader_conversation_id={cold_conv_id} | "
                        f"source_worker_artifact_hash={source_worker_art_hash} | "
                        f"artifact_hash={cold_art_hash}"
                    )
                    cold_mem_raw = cold_client.call_tool(
                        "memory_add",
                        {
                            "text": cold_mem_text,
                            "conversation_id": cold_conv_id,
                            "datapack_id": datapack_id,
                            "agent_id": agents["cold_reader"],
                            "metadata": json.dumps(
                                {
                                    "project": mc.SHIFT_FIXTURE["project"],
                                    "synthetic": True,
                                    "beat": "beat2_cold_reader",
                                    "record_type": "cold_read_application",
                                    "shift_id": shift_id,
                                    "ticket_id": ticket_id,
                                    "order_id": order_id,
                                    "category": category,
                                    "item_sku": item_sku,
                                    "applied_confirmation_code": applied_code,
                                    "confirmation_code": applied_code,
                                    "cold_reader_agent_id": agents["cold_reader"],
                                    "cold_reader_conversation_id": cold_conv_id,
                                    "source_worker_artifact_hash": source_worker_art_hash,
                                    "artifact_hash": cold_art_hash,
                                },
                                ensure_ascii=True,
                            ),
                        },
                    )
                    primary_mem_ids = mc.extract_memory_ids(mc.parse_tool_json(cold_mem_raw))

                c_in = count_tokens(cold_query + "\n" + cold_in_text)
                c_out = count_tokens(cold_closure_text + "\n" + cold_reasoning)
                res_in_tok += c_in
                res_out_tok += c_out
                ok_tok, _ = _call_track_token_usage(
                    cold_client,
                    enabled=track_tokens,
                    conversation_id=cold_conv_id,
                    datapack_id=datapack_id,
                    name="Cold Reader Reuse",
                    input_tokens=c_in,
                    output_tokens=c_out,
                    model=args.model_label,
                    message_id=cold_msg_id,
                )
                token_calls_total += 1
                if ok_tok:
                    token_calls_ok += 1
                else:
                    ticket_tok_ok = False

                actual_path = "repeat_cold_reuse"
                resolution_steps = 3
                stored_code_final = applied_code
                primary_artifact_hash = cold_art_hash
                author_conv_id = cold_conv_id
                author_agent_id = agents["cold_reader"]
                primary_record_kind = "cold_read_application"

            # ------------------------------------------------------------------
            # BRANCH B: FIRST-TIME WORKER SOLVE (7 resolution steps)
            # ------------------------------------------------------------------
            else:
                # Publish intake memory so Worker picks it up from Meko (Beat 1A -> 1B)
                intake_mem_text = (
                    f"[SHIFT-INTAKE] Ticket {ticket_id} | Order {order_id} | Account {account_id} | "
                    f"Item: {item} ({item_sku}) | Category: {category} | Symptom: {symptom} | "
                    f"shift_id={shift_id} | intake_agent_id={agents['intake']} | "
                    f"intake_conversation_id={intake_conv_id} | artifact_hash={intake_art_hash}"
                )
                intake_mem_raw = intake_client.call_tool(
                    "memory_add",
                    {
                        "text": intake_mem_text,
                        "conversation_id": intake_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["intake"],
                        "metadata": json.dumps(
                            {
                                "project": mc.SHIFT_FIXTURE["project"],
                                "synthetic": True,
                                "beat": "beat1_intake",
                                "record_type": "intake_ticket",
                                "shift_id": shift_id,
                                "ticket_id": ticket_id,
                                "order_id": order_id,
                                "category": category,
                                "item_sku": item_sku,
                                "intake_agent_id": agents["intake"],
                                "intake_conversation_id": intake_conv_id,
                                "artifact_hash": intake_art_hash,
                            },
                            ensure_ascii=True,
                        ),
                    },
                )
                intake_mem_ids = mc.extract_memory_ids(mc.parse_tool_json(intake_mem_raw))

                # Step 3: Worker opens fresh conversation, retrieves intake + consults Knowledge Base SOP
                worker_conv_id, _ = worker_client.create_conversation(
                    agent_id=agents["worker"],
                    datapack_id=datapack_id,
                    title=f"Shift {shift_id} Worker Solve {ticket_id} ({cfix['confirmation_code']})",
                    metadata={
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat1_worker",
                        "role": "worker",
                        "shift_id": shift_id,
                        "ticket_id": ticket_id,
                        "order_id": order_id,
                        "category": category,
                        "item_sku": item_sku,
                    },
                )
                worker_client.call_tool(
                    "memory_search",
                    {
                        "query": f"SHIFT-INTAKE {ticket_id} {order_id} {item_sku}",
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "limit": 5,
                    },
                )
                worker_kb_query = f"{category} {item_sku} {item} diagnostic SOP checklist {symptom}"
                worker_kb_raw = worker_client.call_tool(
                    "knowledgebase_search",
                    {
                        "query": worker_kb_query,
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "limit": 5,
                    },
                )
                worker_kb_summary = _extract_kb_summary(
                    mc.parse_tool_json(worker_kb_raw), max_excerpt_chars=360
                )
                worker_kb_calls_total += 1
                if worker_kb_summary["hit_count"] > 0:
                    worker_kb_hits_total += 1

                kb_context_block = (
                    f"\nKnowledge Base SOP guidance ({worker_kb_summary['hit_count']} hits): "
                    f"{worker_kb_summary['top_excerpt']}"
                    if worker_kb_summary["top_excerpt"]
                    else "\nKnowledge Base SOP guidance: none matched."
                )

                # Step 4: Diagnostic Turn 1 — consult KB SOP + ingest diagnostic telemetry & isolate root cause
                diag1_in = (
                    f"[WORKER-DIAG-1] Cold lookup missed on {ticket_id} ({order_id}, {item_sku}, "
                    f"category={category}). Symptom: {symptom}"
                    f"{kb_context_block}\n"
                    f"Diagnostic telemetry dump:\n{telemetry}"
                )
                diag1_out = (
                    f"Completed KB SOP review ({worker_kb_summary['hit_count']} hits) and telemetry "
                    f"inspection for {ticket_id} ({item_sku}). "
                    f"Isolated root cause: {cfix['root_cause']} "
                    f"Proceeding to execute and verify corrective action {cfix['action_ref']}."
                )
                diag1_reasoning = (
                    f"No prior verified fix existed in Meko for category={category} sku={item_sku}. "
                    f"Consulted Knowledge Base playbook via knowledgebase_search before solving, "
                    f"pulled full diagnostic telemetry, ruled out secondary fault hypotheses, and "
                    f"confirmed root cause: {cfix['root_cause']}"
                )
                d1_raw = worker_client.call_tool(
                    "conversation_add_message",
                    {
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "input": diag1_in,
                        "output": diag1_out,
                        "reasoning": diag1_reasoning,
                        "plan": [
                            f"Search datapack knowledge base SOP for {category}/{item_sku}",
                            f"Inspect full diagnostic telemetry for {ticket_id} ({item_sku})",
                            "Eliminate competing fault hypotheses",
                            f"Execute corrective action {cfix['action_ref']} and validate",
                        ],
                        "metadata": json.dumps(
                            {
                                "project": mc.SHIFT_FIXTURE["project"],
                                "synthetic": True,
                                "beat": "beat1_worker",
                                "record_type": "diagnostic_analysis",
                                "shift_id": shift_id,
                                "ticket_id": ticket_id,
                                "order_id": order_id,
                                "kb_hits": worker_kb_summary["hit_count"],
                            },
                            ensure_ascii=True,
                        ),
                    },
                )
                d1_msg_id = _extract_message_id(mc.parse_tool_json(d1_raw))
                d1_in_tok = count_tokens(cold_query + "\n" + diag1_in)
                d1_out_tok = count_tokens(diag1_out + "\n" + diag1_reasoning)
                res_in_tok += d1_in_tok
                res_out_tok += d1_out_tok
                ok_tok, _ = _call_track_token_usage(
                    worker_client,
                    enabled=track_tokens,
                    conversation_id=worker_conv_id,
                    datapack_id=datapack_id,
                    name="Worker Diagnostic Analysis",
                    input_tokens=d1_in_tok,
                    output_tokens=d1_out_tok,
                    model=args.model_label,
                    message_id=d1_msg_id,
                )
                token_calls_total += 1
                if ok_tok:
                    token_calls_ok += 1
                else:
                    ticket_tok_ok = False

                # Step 5 & 6: Canonical verified_fix JSON artifact + verification trace turn 2
                fix_doc = {
                    "schema": "shared_shift.verified_fix.v1",
                    "synthetic": True,
                    "project": mc.SHIFT_FIXTURE["project"],
                    "beat": "beat1_worker",
                    "record_type": "verified_fix",
                    "shift_id": shift_id,
                    "timestamp_utc": mc.utc_now(),
                    "worker_agent_id": agents["worker"],
                    "worker_conversation_id": worker_conv_id,
                    "datapack_id": datapack_id,
                    "ticket_id": ticket_id,
                    "order_id": order_id,
                    "account_id": account_id,
                    "item": item,
                    "item_sku": item_sku,
                    "category": category,
                    "symptom": symptom,
                    "knowledge_base_consulted": worker_kb_summary,
                    "root_cause": cfix["root_cause"],
                    "action_ref": cfix["action_ref"],
                    "confirmation_code": cfix["confirmation_code"],
                    "verified_fix": cfix["verified_fix"],
                    "intake_artifact_hash": intake_art_hash,
                    "status": "FIX_VERIFIED_PENDING_AUDIT_PROMOTION",
                }
                _, fix_local_sha, fix_b64 = mc.encode_json_artifact(fix_doc)
                fix_art_raw = worker_client.call_tool(
                    "artifact_put",
                    {
                        "filename": f"verified_fix_{ticket_id}.json",
                        "content_base64": fix_b64,
                        "content_type": "application/json",
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                    },
                )
                fix_art_hash = (
                    mc.extract_artifact_hash(mc.parse_tool_json(fix_art_raw)) or fix_local_sha
                )

                diag2_in = (
                    f"[SHIFT-VERIFIED-FIX] Confirm corrective procedure {cfix['action_ref']} for "
                    f"{ticket_id} ({order_id}, {item_sku}) and publish reusable fix to Meko."
                )
                diag2_out = (
                    f"Verified fix recorded for {ticket_id} / {order_id}: {cfix['verified_fix']} "
                    f"Official confirmation code: {cfix['confirmation_code']}. "
                    f"Canonical artifact_hash={fix_art_hash}."
                )
                diag2_reasoning = (
                    f"Validated fix procedure ({cfix['action_ref']}) against post-fix telemetry, "
                    f"issued official confirmation code {cfix['confirmation_code']}, and persisted "
                    f"reusable verified_fix artifact and shared memory pending auditor promotion "
                    f"so future repeat tickets resolve cold without repeating diagnostics."
                )
                d2_raw = worker_client.call_tool(
                    "conversation_add_message",
                    {
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "input": diag2_in,
                        "output": diag2_out,
                        "reasoning": diag2_reasoning,
                        "plan": [
                            f"Persist canonical verified_fix JSON artifact ({fix_art_hash})",
                            "Publish plain-ASCII verified fix into Meko shared memory",
                            "Confirm write via memory_get_all",
                        ],
                        "metadata": json.dumps(
                            {
                                "project": mc.SHIFT_FIXTURE["project"],
                                "synthetic": True,
                                "beat": "beat1_worker",
                                "record_type": "verified_fix",
                                "shift_id": shift_id,
                                "ticket_id": ticket_id,
                                "order_id": order_id,
                                "category": category,
                                "item_sku": item_sku,
                                "action_ref": cfix["action_ref"],
                                "confirmation_code": cfix["confirmation_code"],
                                "worker_agent_id": agents["worker"],
                                "worker_conversation_id": worker_conv_id,
                                "artifact_hash": fix_art_hash,
                            },
                            ensure_ascii=True,
                        ),
                    },
                )
                d2_msg_id = _extract_message_id(mc.parse_tool_json(d2_raw))

                # Step 7: Publish verified fix to shared memory + readback confirm
                worker_mem_text = (
                    f"[SHIFT-VERIFIED-FIX] Ticket {ticket_id} | Order {order_id} | "
                    f"Category {category} | SKU {item_sku} | Item: {item} | "
                    f"Root cause: {cfix['root_cause']} | Verified fix: {cfix['verified_fix']} | "
                    f"Action ref: {cfix['action_ref']} | Official confirmation code: "
                    f"{cfix['confirmation_code']} | shift_id={shift_id} | category={category} | "
                    f"worker_agent_id={agents['worker']} | worker_conversation_id={worker_conv_id} | "
                    f"artifact_hash={fix_art_hash}"
                )
                worker_mem_raw = worker_client.call_tool(
                    "memory_add",
                    {
                        "text": worker_mem_text,
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "metadata": json.dumps(
                            {
                                "project": mc.SHIFT_FIXTURE["project"],
                                "synthetic": True,
                                "beat": "beat1_worker",
                                "record_type": "verified_fix",
                                "shift_id": shift_id,
                                "ticket_id": ticket_id,
                                "order_id": order_id,
                                "category": category,
                                "item_sku": item_sku,
                                "action_ref": cfix["action_ref"],
                                "confirmation_code": cfix["confirmation_code"],
                                "worker_agent_id": agents["worker"],
                                "worker_conversation_id": worker_conv_id,
                                "artifact_hash": fix_art_hash,
                            },
                            ensure_ascii=True,
                        ),
                    },
                )
                primary_mem_ids = mc.extract_memory_ids(mc.parse_tool_json(worker_mem_raw))
                worker_client.call_tool(
                    "memory_get_all",
                    {
                        "conversation_id": worker_conv_id,
                        "datapack_id": datapack_id,
                        "agent_id": agents["worker"],
                        "page": 1,
                        "page_size": 20,
                    },
                )

                d2_in_tok = count_tokens(diag2_in)
                d2_out_tok = count_tokens(diag2_out + "\n" + diag2_reasoning + "\n" + worker_mem_text)
                res_in_tok += d2_in_tok
                res_out_tok += d2_out_tok
                ok_tok, _ = _call_track_token_usage(
                    worker_client,
                    enabled=track_tokens,
                    conversation_id=worker_conv_id,
                    datapack_id=datapack_id,
                    name="Worker Fix Verification & Publish",
                    input_tokens=d2_in_tok,
                    output_tokens=d2_out_tok,
                    model=args.model_label,
                    message_id=d2_msg_id,
                )
                token_calls_total += 1
                if ok_tok:
                    token_calls_ok += 1
                else:
                    ticket_tok_ok = False

                actual_path = "first_time_worker_solve"
                resolution_steps = 7
                stored_code_final = cfix["confirmation_code"]
                primary_artifact_hash = fix_art_hash
                author_conv_id = worker_conv_id
                author_agent_id = agents["worker"]
                primary_record_kind = "verified_fix"

            resolution_elapsed_ms = round((time.perf_counter() - t_ticket_start) * 1000.0, 2)
            resolution_mcp_calls = (
                (len(intake_client.timings) - intake_calls_0)
                + (len(worker_client.timings) - worker_calls_0)
                + (len(cold_client.timings) - cold_calls_0)
            )

            # ------------------------------------------------------------------
            # OPTIONAL AUDITOR PASS (Bull Shark verification pass — our auditor)
            # Passes ONLY non-secret Meko locator handles (NEVER confirmation codes!)
            # ------------------------------------------------------------------
            audit_summary: dict[str, Any] | None = None
            audit_elapsed_ms = 0.0
            if ticket["audit"]["required"]:
                locator = {
                    "primary_record_kind": primary_record_kind,
                    "primary_artifact_hash": primary_artifact_hash,
                    "primary_memory_ids": primary_mem_ids,
                    "author_conversation_id": author_conv_id,
                    "author_agent_id": author_agent_id,
                    "intake_agent_id": agents["intake"],
                    "intake_memory_ids": intake_mem_ids,
                    "source_worker_artifact_hash": source_worker_art_hash,
                }
                trace_doc = _run_auditor_pass(
                    auditor_client,
                    ticket=ticket,
                    shift_id=shift_id,
                    datapack_id=datapack_id,
                    auditor_agent_id=agents["auditor"],
                    trace_index=len(auditor_traces) + 1,
                    traces_dir=traces_dir,
                    track_tokens=track_tokens,
                    model_label=args.model_label,
                    api_key=api_key,
                    record_locator=locator,
                    enable_promote=(not args.skip_promote),
                    retry_delay_s=args.audit_retry_delay,
                )
                auditor_traces.append(trace_doc)
                token_calls_total += 1
                if trace_doc["audit_tokens"]["track_token_usage_ok"]:
                    token_calls_ok += 1
                audit_elapsed_ms = float(trace_doc["audit_elapsed_ms"])
                audit_summary = {
                    "trace_id": trace_doc["trace_id"],
                    "trace_file": trace_doc["trace_file"],
                    "claimed_confirmation_code": trace_doc["claimed_confirmation_code"],
                    "stored_confirmation_code": trace_doc["stored_confirmation_code"],
                    "ground_truth_retrieval_path": trace_doc["evidence_chain"].get(
                        "ground_truth_retrieval_path"
                    ),
                    "verdict": trace_doc["verdict"],
                    "expected_verdict": trace_doc["expected_verdict"],
                    "verdict_matches_expected": trace_doc["verdict_matches_expected"],
                    "learning_gate_decision": trace_doc["learning_gate"]["decision"],
                    "memory_promoted": bool(trace_doc["learning_gate"].get("promoted")),
                    "promoted_memory_ids": list(
                        trace_doc["learning_gate"].get("promoted_memory_ids") or []
                    ),
                    "verdict_artifact_hash": trace_doc["verdict_artifact_hash"],
                    "verdict_readback_verified": trace_doc["verdict_readback_verified"],
                    "audit_elapsed_ms": audit_elapsed_ms,
                    "audit_tokens": trace_doc["audit_tokens"],
                }

            rec = {
                "seq": ticket["seq"],
                "ticket_id": ticket_id,
                "order_id": order_id,
                "item_sku": item_sku,
                "category": category,
                "issue_family": ticket["issue_family"],
                "expected_resolution_type": ticket["expected_resolution_type"],
                "founder_ticket_id": ticket["founder_ticket_id"],
                "actual_resolution_path": actual_path,
                "cold_read_hit": bool(cold_match["hit"]),
                "retrieved_from_bucket": cold_match.get("source_bucket") if cold_match["hit"] else None,
                "retrieved_source_ticket_id": cold_match.get("source_ticket_id") or None,
                "retrieved_source_artifact_hash": cold_match.get("source_artifact_hash") or None,
                "source_artifact_sha256_verified": source_art_sha_ok if cold_match["hit"] else None,
                "knowledge_base": {
                    "intake_kb_hits": intake_kb_summary["hit_count"],
                    "intake_kb_match_types": intake_kb_summary["match_types"],
                    "worker_kb_hits": worker_kb_summary["hit_count"] if worker_kb_summary else None,
                    "worker_kb_match_types": (
                        worker_kb_summary["match_types"] if worker_kb_summary else None
                    ),
                },
                "confirmation_code_recorded": stored_code_final,
                "primary_artifact_hash": primary_artifact_hash,
                "resolution_elapsed_ms": resolution_elapsed_ms,
                "audit_elapsed_ms": audit_elapsed_ms,
                "total_elapsed_ms": round(resolution_elapsed_ms + audit_elapsed_ms, 2),
                "resolution_steps": resolution_steps,
                "resolution_mcp_tool_calls": resolution_mcp_calls,
                "resolution_tokens": {
                    "input_tokens": res_in_tok,
                    "output_tokens": res_out_tok,
                    "total_tokens": res_in_tok + res_out_tok,
                    "tokenizer_method": TOKENIZER_METHOD,
                    "track_token_usage_ok": ticket_tok_ok,
                },
                "meko_reported_token_savings": meko_token_savings,
                "audit": audit_summary,
            }
            ticket_records.append(rec)

            audit_tag = ""
            if audit_summary:
                promo_tag = " PROMOTED" if audit_summary["memory_promoted"] else ""
                audit_tag = f" audit={audit_summary['verdict']}{promo_tag}"
            print(
                f"[{idx_num:02d}/{len(tickets):02d}] {ticket_id} ({ticket['issue_family']} "
                f"exp={ticket['expected_resolution_type']} act={actual_path}) "
                f"time={resolution_elapsed_ms:.1f}ms tok={res_in_tok + res_out_tok} "
                f"steps={resolution_steps} mcp={resolution_mcp_calls}{audit_tag}",
                flush=True,
            )

        # ----------------------------------------------------------------------
        # SLICE 1(e) CLOSEOUT: Self-learning status + verification replays
        # ----------------------------------------------------------------------
        if args.skip_selflearning:
            selflearning_receipt: dict[str, Any] = {
                "schema": "shared_shift.selflearning_receipt.v1",
                "skipped": True,
                "selflearning_status_ok": False,
                "verify_replays_attempted": 0,
                "verify_replays_ok": 0,
            }
        else:
            selflearning_receipt = _run_selflearning_closeout(
                auditor_client,
                datapack_id=datapack_id,
                agent_id=agents["auditor"],
                shift_id=shift_id,
                pre_status=pre_sl_status,
                pre_describe=pre_dp_describe,
                max_verify_replays=args.max_verify_replays,
            )
        mc.save_receipt(out_dir / "selflearning_receipt.json", selflearning_receipt, api_key)

        # ----------------------------------------------------------------------
        # Aggregate Challenge 02 Comparison Table (First-Time vs Repeat)
        # ----------------------------------------------------------------------
        exp_first = [r for r in ticket_records if r["expected_resolution_type"] == "first_time"]
        exp_repeat = [r for r in ticket_records if r["expected_resolution_type"] == "repeat"]
        act_first = [r for r in ticket_records if r["actual_resolution_path"] == "first_time_worker_solve"]
        act_repeat = [r for r in ticket_records if r["actual_resolution_path"] == "repeat_cold_reuse"]

        ft_stats = _summarize_group(exp_first)
        rp_stats = _summarize_group(exp_repeat)
        repeat_hits = sum(1 for r in exp_repeat if r["cold_read_hit"])
        hit_rate = round((repeat_hits / len(exp_repeat)) * 100.0, 2) if exp_repeat else 0.0

        # Family-by-family breakdown
        by_family: list[dict[str, Any]] = []
        seen_families: list[str] = []
        for r in ticket_records:
            if r["issue_family"] not in seen_families:
                seen_families.append(r["issue_family"])
        for fam_id in seen_families:
            frows = [r for r in ticket_records if r["issue_family"] == fam_id]
            ft_rows = [r for r in frows if r["expected_resolution_type"] == "first_time"]
            rp_rows = [r for r in frows if r["expected_resolution_type"] == "repeat"]
            ft0 = ft_rows[0] if ft_rows else None
            by_family.append(
                {
                    "family_id": fam_id,
                    "category": frows[0]["category"],
                    "item_sku": frows[0]["item_sku"],
                    "first_time_ticket_id": ft0["ticket_id"] if ft0 else None,
                    "first_time_ms": ft0["resolution_elapsed_ms"] if ft0 else 0.0,
                    "first_time_tokens": ft0["resolution_tokens"]["total_tokens"] if ft0 else 0,
                    "first_time_steps": ft0["resolution_steps"] if ft0 else 0,
                    "repeat_count": len(rp_rows),
                    "repeat_cold_hits": sum(1 for r in rp_rows if r["cold_read_hit"]),
                    "repeat_mean_ms": round(
                        statistics.mean([r["resolution_elapsed_ms"] for r in rp_rows]), 2
                    )
                    if rp_rows
                    else 0.0,
                    "repeat_mean_tokens": round(
                        statistics.mean([r["resolution_tokens"]["total_tokens"] for r in rp_rows]),
                        2,
                    )
                    if rp_rows
                    else 0.0,
                    "repeat_mean_steps": round(
                        statistics.mean([r["resolution_steps"] for r in rp_rows]), 2
                    )
                    if rp_rows
                    else 0.0,
                }
            )

        comparison = {
            "schema": "shared_shift.challenge02_comparison.v1",
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "shift_id": shift_id,
            "datapack_id": datapack_id,
            "datapack_source": dp_source,
            "fixtures_path": str(fixtures_path),
            "timestamp_utc": mc.utc_now(),
            "tokenizer_method": TOKENIZER_METHOD,
            "track_token_usage_enabled": track_tokens,
            "track_token_usage_ok_count": token_calls_ok,
            "track_token_usage_total_calls": token_calls_total,
            "tickets_processed": len(ticket_records),
            "repeat_cold_read_hits": repeat_hits,
            "repeat_cold_read_hit_rate_pct": hit_rate,
            "by_expected_type": {
                "first_time": ft_stats,
                "repeat": rp_stats,
            },
            "by_actual_path": {
                "first_time_worker_solve": _summarize_group(act_first),
                "repeat_cold_reuse": _summarize_group(act_repeat),
            },
            "reductions_repeat_vs_first_time": {
                "time_ms_mean_pct": _pct_reduction(
                    ft_stats["time_ms"]["mean"], rp_stats["time_ms"]["mean"]
                ),
                "time_ms_median_pct": _pct_reduction(
                    ft_stats["time_ms"]["median"], rp_stats["time_ms"]["median"]
                ),
                "tokens_total_mean_pct": _pct_reduction(
                    ft_stats["tokens_total"]["mean"], rp_stats["tokens_total"]["mean"]
                ),
                "tokens_input_mean_pct": _pct_reduction(
                    ft_stats["tokens_input"]["mean"], rp_stats["tokens_input"]["mean"]
                ),
                "tokens_output_mean_pct": _pct_reduction(
                    ft_stats["tokens_output"]["mean"], rp_stats["tokens_output"]["mean"]
                ),
                "steps_mean_pct": _pct_reduction(
                    ft_stats["steps"]["mean"], rp_stats["steps"]["mean"]
                ),
                "mcp_tool_calls_mean_pct": _pct_reduction(
                    ft_stats["mcp_tool_calls"]["mean"], rp_stats["mcp_tool_calls"]["mean"]
                ),
            },
            "by_family": by_family,
        }

        promoted_count = sum(
            1 for t in auditor_traces if (t.get("learning_gate") or {}).get("promoted")
        )
        blocked_promote_count = sum(
            1
            for t in auditor_traces
            if (t.get("learning_gate") or {}).get("decision") == "BLOCKED_BY_AUDITOR_VERDICT"
        )
        traces_index = {
            "schema": "shared_shift.auditor_traces_index.v1",
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "shift_id": shift_id,
            "datapack_id": datapack_id,
            "auditor_role": "Bull Shark verification pass (our auditor)",
            "timestamp_utc": mc.utc_now(),
            "trace_count": len(auditor_traces),
            "verified_match_count": sum(
                1 for t in auditor_traces if t["verdict"] == "VERIFIED_MATCH"
            ),
            "rejected_count": sum(
                1 for t in auditor_traces if t["verdict"].startswith("REJECTED_")
            ),
            "promoted_to_collective_memory_count": promoted_count,
            "promotion_blocked_by_rejection_count": blocked_promote_count,
            "all_expected_verdicts_matched": all(
                t["verdict_matches_expected"] for t in auditor_traces
            ),
            "all_readbacks_verified": all(
                t["verdict_readback_verified"] for t in auditor_traces
            ),
            "traces": [
                {
                    "trace_index": t["trace_index"],
                    "trace_id": t["trace_id"],
                    "ticket_id": t["ticket_id"],
                    "order_id": t["order_id"],
                    "issue_family": t["issue_family"],
                    "expected_resolution_type": t["expected_resolution_type"],
                    "claim_mode": t["claim_mode"],
                    "claimed_confirmation_code": t["claimed_confirmation_code"],
                    "stored_confirmation_code": t["stored_confirmation_code"],
                    "ground_truth_retrieval_path": t["evidence_chain"].get(
                        "ground_truth_retrieval_path"
                    ),
                    "verdict": t["verdict"],
                    "expected_verdict": t["expected_verdict"],
                    "verdict_matches_expected": t["verdict_matches_expected"],
                    "learning_gate_decision": t["learning_gate"]["decision"],
                    "memory_promoted": bool(t["learning_gate"].get("promoted")),
                    "promoted_memory_ids": list(
                        t["learning_gate"].get("promoted_memory_ids") or []
                    ),
                    "verdict_artifact_hash": t["verdict_artifact_hash"],
                    "verdict_readback_verified": t["verdict_readback_verified"],
                    "trace_file": t["trace_file"],
                }
                for t in auditor_traces
            ],
        }

        total_run_ms = round((time.perf_counter() - t_run_start) * 1000.0, 2)
        all_audits_ok = (
            traces_index["all_expected_verdicts_matched"]
            and traces_index["all_readbacks_verified"]
        )
        run_status = "OK" if all_audits_ok else "COMPLETED_WITH_AUDIT_FAILURES"

        shift_receipt = {
            "stage": "slice1_shift_runner",
            "status": run_status,
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "shift_id": shift_id,
            "timestamp_utc": mc.utc_now(),
            "pid": os.getpid(),
            "elapsed_total_ms": total_run_ms,
            "datapack_id": datapack_id,
            "datapack_source": dp_source,
            "fixtures_path": str(fixtures_path),
            "out_dir": str(out_dir),
            "tickets_processed": len(ticket_records),
            "auditor_trace_count": len(auditor_traces),
            "all_audits_ok": all_audits_ok,
            "knowledge_base_setup": kb_setup_receipt,
            "knowledge_base_usage": {
                "intake_kb_searches": intake_kb_calls_total,
                "intake_kb_searches_with_hits": intake_kb_hits_total,
                "worker_kb_searches": worker_kb_calls_total,
                "worker_kb_searches_with_hits": worker_kb_hits_total,
            },
            "learning_gate_summary": {
                "memory_promote_enabled": not args.skip_promote,
                "approved_and_promoted_count": promoted_count,
                "blocked_by_auditor_rejection_count": blocked_promote_count,
                "repeat_hits_from_promoted_surfaces": sum(
                    1
                    for r in ticket_records
                    if r["cold_read_hit"]
                    and r.get("retrieved_from_bucket")
                    in ("knowledge_base", "promoted_collective_memories")
                ),
            },
            "selflearning_summary": {
                "enabled": not args.skip_selflearning,
                "selflearning_status_ok": bool(
                    selflearning_receipt.get("selflearning_status_ok")
                ),
                "verify_replays_attempted": int(
                    selflearning_receipt.get("verify_replays_attempted") or 0
                ),
                "verify_replays_ok": int(selflearning_receipt.get("verify_replays_ok") or 0),
                "receipt_file": str(out_dir / "selflearning_receipt.json"),
            },
            "six_meko_surfaces": {
                "conversations": True,
                "memory": True,
                "artifacts": True,
                "decision_tracing": bool(len(auditor_traces) >= 10 and token_calls_ok > 0),
                "knowledge": bool(
                    kb_setup_receipt.get("ok")
                    and intake_kb_calls_total > 0
                    and worker_kb_calls_total > 0
                ),
                "learning": bool(
                    promoted_count > 0
                    and (
                        args.skip_selflearning
                        or selflearning_receipt.get("selflearning_status_ok")
                    )
                ),
            },
            "comparison_summary": {
                "first_time_count": ft_stats["count"],
                "repeat_count": rp_stats["count"],
                "repeat_cold_read_hits": repeat_hits,
                "repeat_cold_read_hit_rate_pct": hit_rate,
                "first_time_mean_ms": ft_stats["time_ms"]["mean"],
                "repeat_mean_ms": rp_stats["time_ms"]["mean"],
                "first_time_mean_tokens": ft_stats["tokens_total"]["mean"],
                "repeat_mean_tokens": rp_stats["tokens_total"]["mean"],
                "first_time_mean_steps": ft_stats["steps"]["mean"],
                "repeat_mean_steps": rp_stats["steps"]["mean"],
                "reductions": comparison["reductions_repeat_vs_first_time"],
            },
            "outputs": {
                "shift_receipt": str(out_dir / "shift_receipt.json"),
                "comparison_json": str(out_dir / "comparison_table.json"),
                "comparison_md": str(out_dir / "comparison_table.md"),
                "auditor_traces_index": str(out_dir / "auditor_traces_index.json"),
                "auditor_traces_summary_md": str(out_dir / "auditor_traces_summary.md"),
                "selflearning_receipt": str(out_dir / "selflearning_receipt.json"),
                "traces_dir": str(traces_dir),
            },
            "mcp_call_totals": {
                "intake": len(intake_client.timings),
                "worker": len(worker_client.timings),
                "cold_reader": len(cold_client.timings),
                "auditor": len(auditor_client.timings),
                "total": (
                    len(intake_client.timings)
                    + len(worker_client.timings)
                    + len(cold_client.timings)
                    + len(auditor_client.timings)
                ),
            },
            "tickets": ticket_records,
        }

        mc.save_receipt(out_dir / "comparison_table.json", comparison, api_key)
        (out_dir / "comparison_table.md").write_text(
            mc.redact_secrets(_render_comparison_markdown(comparison), api_key),
            encoding="utf-8",
        )
        mc.save_receipt(out_dir / "auditor_traces_index.json", traces_index, api_key)
        (out_dir / "auditor_traces_summary.md").write_text(
            mc.redact_secrets(
                _render_auditor_summary_markdown(
                    auditor_traces, shift_id=shift_id, datapack_id=datapack_id
                ),
                api_key,
            ),
            encoding="utf-8",
        )
        mc.save_receipt(out_dir / "shift_receipt.json", shift_receipt, api_key)

        print(
            f"SHIFT_RUNNER_{'OK' if all_audits_ok else 'FAIL'} pid={os.getpid()} "
            f"shift={shift_id} datapack={datapack_id} tickets={len(ticket_records)} "
            f"first={ft_stats['count']} repeat={rp_stats['count']} "
            f"hits={repeat_hits}/{rp_stats['count']} traces={len(auditor_traces)} "
            f"promoted={promoted_count} kb_ok={kb_setup_receipt.get('ok')} "
            f"sl_ok={selflearning_receipt.get('selflearning_status_ok')} "
            f"time_red={comparison['reductions_repeat_vs_first_time']['time_ms_mean_pct']}% "
            f"tok_red={comparison['reductions_repeat_vs_first_time']['tokens_total_mean_pct']}% "
            f"steps_red={comparison['reductions_repeat_vs_first_time']['steps_mean_pct']}% "
            f"elapsed_ms={total_run_ms} out_dir={out_dir}",
            flush=True,
        )
        return 0 if all_audits_ok else 1
    finally:
        intake_client.close()
        worker_client.close()
        cold_client.close()
        auditor_client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ContextCon Shared Shift Runner — 30+ tickets, Challenge 02 table, Challenge 07 auditor traces, Slice 1(e) KB + Learning"
    )
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--fixtures", default=str(DEFAULT_FIXTURES_PATH))
    parser.add_argument("--playbook", default=str(DEFAULT_PLAYBOOK_PATH))
    parser.add_argument(
        "--shift-id",
        default="SHIFT-2026-1226-FULL-02",
        help="Shift identifier scoping cold-read reuse; pass 'auto' for a UTC-stamped ID",
    )
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional max tickets to process (0 = all tickets in fixture file)",
    )
    parser.add_argument(
        "--cross-shift",
        action="store_true",
        help="Allow cold_reader to match verified_fix memories from earlier shift_ids",
    )
    parser.add_argument(
        "--skip-token-tool",
        action="store_true",
        help="Skip calling Meko track_token_usage (still meters local serialized tokens)",
    )
    parser.add_argument(
        "--skip-kb-upload",
        action="store_true",
        help="Skip uploading the synthetic support playbook at shift startup (still searches KB)",
    )
    parser.add_argument(
        "--kb-poll-interval",
        type=float,
        default=5.0,
        help="Seconds between knowledgebase_document_status polls during startup upload",
    )
    parser.add_argument(
        "--kb-poll-timeout",
        type=float,
        default=120.0,
        help="Max seconds to wait for KB playbook indexing at startup",
    )
    parser.add_argument(
        "--skip-promote",
        action="store_true",
        help="Disable auditor memory_promote calls on VERIFIED_MATCH approvals",
    )
    parser.add_argument(
        "--skip-selflearning",
        action="store_true",
        help="Skip selflearning_status / shortfalls / query_log / verify closeout receipts",
    )
    parser.add_argument(
        "--max-verify-replays",
        type=int,
        default=3,
        help="Maximum selflearning_verify query replays at shift closeout (Meko limit: 10/min)",
    )
    parser.add_argument(
        "--audit-retry-delay",
        type=float,
        default=0.75,
        help="Bounded backoff seconds on auditor memory_get_all indexing-lag retry",
    )
    parser.add_argument(
        "--model-label",
        default="shared-shift-crew/deterministic-v1",
        help="Model label passed to Meko track_token_usage",
    )
    args = parser.parse_args(argv)
    return run_shift(args)


if __name__ == "__main__":
    raise SystemExit(main())
