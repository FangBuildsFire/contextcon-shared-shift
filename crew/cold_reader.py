#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Beat 2: Cold Reader (fresh session = cold reader).

Runs in a brand-new OS process with a brand-new MCP session, brand-new conversation,
distinct agent_id, and ZERO shared local state (never reads intake/worker receipt files):
  1. Queries the dedicated Meko datapack cold via memory_search AND context_search.
  2. Extracts the verified fix, official confirmation code, and canonical worker
     artifact hash purely from Meko shared memory.
  3. Cross-verifies the canonical JSON artifact via artifact_get (cross-agent) when
     an artifact hash is discovered in shared memory, checking SHA-256 integrity.
  4. Applies the retrieved fix cold to draft the shift closure handoff, persisting
     its Beat 2 application trace (artifact_put, conversation_add_message, memory_add).

Fails loudly (exit 1, status=COLD_READ_MISS) if no verified fix can be retrieved cold.

Usage (direct or via FangLaunchQueue):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\cold_reader.py
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meko_client as mc  # noqa: E402

CODE_RE = re.compile(r"\bCF-\d{4}\b")
HASH_RE = re.compile(r"artifact_hash=([0-9a-f]{64})")
HOLD_RE = re.compile(r"\bHOLD-[A-Z0-9\-]+\b")


def _row_text(row: dict[str, Any]) -> str:
    return str(
        row.get("memory")
        or row.get("data")
        or row.get("text")
        or row.get("content")
        or row.get("chunk_text")
        or ""
    )


def _collect_memory_rows(*responses: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(items: Any) -> None:
        if not isinstance(items, list):
            return
        for row in items:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or row.get("memory_id") or "")
            if rid and rid in seen_ids:
                continue
            if rid:
                seen_ids.add(rid)
            rows.append(row)

    for parsed in responses:
        if isinstance(parsed, dict):
            if isinstance(parsed.get("memories"), list):
                _add(parsed["memories"])
            res = parsed.get("results")
            if isinstance(res, list):
                _add(res)
            elif isinstance(res, dict):
                _add(res.get("memory"))
                _add(res.get("knowledge_base"))
    return rows


def _extract_verified_fix_from_rows(
    rows: list[dict[str, Any]], ticket_id: str, order_id: str
) -> dict[str, Any]:
    """
    Extract verified-fix fields purely from retrieved Meko memory / promoted KB rows.
    Prioritizes explicit record_type=='verified_fix' / [SHIFT-VERIFIED-FIX] rows so
    audit-rejection memories mentioning fabricated codes never pollute ground truth.
    """
    candidates: list[dict[str, Any]] = []
    for row in rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        text = _row_text(row)
        if meta.get("record_type") == "audit_verdict" or "[SHIFT-AUDIT-VERDICT]" in text:
            continue
        is_verified_fix = (
            meta.get("record_type") == "verified_fix"
            or "[SHIFT-VERIFIED-FIX]" in text
            or meta.get("beat") == "beat1_worker"
        )
        matches_ticket = (
            ticket_id in text
            or order_id in text
            or meta.get("ticket_id") == ticket_id
            or meta.get("order_id") == order_id
        )
        if is_verified_fix and matches_ticket:
            candidates.append(row)

    if not candidates:
        return {"found": False}

    # Prefer highest score if available
    candidates.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    best = candidates[0]
    meta = best.get("metadata") if isinstance(best.get("metadata"), dict) else {}
    text = _row_text(best)

    code = str(meta.get("confirmation_code") or "").strip()
    if not code:
        m = CODE_RE.search(text)
        code = m.group(0) if m else ""

    artifact_hash = str(meta.get("artifact_hash") or "").strip()
    if not artifact_hash:
        hm = HASH_RE.search(text)
        artifact_hash = hm.group(1) if hm else ""

    hold_ref = str(meta.get("hold_ref") or "").strip()
    if not hold_ref:
        hrm = HOLD_RE.search(text)
        hold_ref = hrm.group(0) if hrm else ""

    return {
        "found": bool(code),
        "memory_ids": [str(r["id"]) for r in candidates if r.get("id")],
        "top_memory_id": str(best.get("id") or ""),
        "confirmation_code": code,
        "hold_ref": hold_ref,
        "artifact_hash": artifact_hash,
        "worker_agent_id": str(meta.get("worker_agent_id") or best.get("agent_id") or ""),
        "worker_conversation_id": str(meta.get("worker_conversation_id") or best.get("run_id") or ""),
        "retrieved_memory_text": text,
    }


def _decode_artifact_json(art_parsed: Any) -> tuple[dict[str, Any] | None, str | None, bool]:
    """Decode base64 JSON from artifact_get and verify SHA-256 matches content_hash."""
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


def run_cold_reader(args: argparse.Namespace) -> int:
    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    agent_id = args.agent_id
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-cold-reader")

        conv_id, conv_parsed = client.create_conversation(
            agent_id=agent_id,
            datapack_id=datapack_id,
            title=f"Shared Shift Beat 2 - Cold Read {args.ticket_id}",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "beat": "beat2_cold_reader",
                "role": "cold_reader",
                "shift_id": args.shift_id,
                "ticket_id": args.ticket_id,
                "order_id": args.order_id,
                "zero_local_state": True,
            },
        )

        # Cold queries across both memory_search and context_search
        mem_search_raw = client.call_tool(
            "memory_search",
            {
                "query": args.query,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 10,
            },
        )
        mem_search_parsed = mc.parse_tool_json(mem_search_raw)

        ctx_search_raw = client.call_tool(
            "context_search",
            {
                "query": args.query,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 10,
            },
        )
        ctx_search_parsed = mc.parse_tool_json(ctx_search_raw)

        rows = _collect_memory_rows(mem_search_parsed, ctx_search_parsed)
        extracted = _extract_verified_fix_from_rows(rows, args.ticket_id, args.order_id)

        if not extracted.get("found"):
            promo_raw = client.call_tool(
                "memory_get_all",
                {
                    "conversation_id": conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agent_id,
                    "promoted": True,
                    "page": 1,
                    "page_size": 100,
                },
            )
            rows = _collect_memory_rows(mc.parse_tool_json(promo_raw))
            extracted = _extract_verified_fix_from_rows(rows, args.ticket_id, args.order_id)

        # If worker artifact hash was discovered cold in memory, fetch and hash-check it cross-agent
        art_get_parsed: Any = None
        worker_artifact_doc: dict[str, Any] | None = None
        worker_artifact_sha256_ok = False
        if extracted.get("artifact_hash"):
            art_get_raw = client.call_tool(
                "artifact_get",
                {
                    "content_hash": extracted["artifact_hash"],
                    "conversation_id": conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agent_id,
                },
            )
            art_get_parsed = mc.parse_tool_json(art_get_raw)
            worker_artifact_doc, _, worker_artifact_sha256_ok = _decode_artifact_json(art_get_parsed)
            if worker_artifact_doc and worker_artifact_sha256_ok:
                # Prefer canonical artifact fields when hash-verified
                if worker_artifact_doc.get("confirmation_code"):
                    extracted["confirmation_code"] = str(worker_artifact_doc["confirmation_code"])
                    extracted["found"] = True
                if worker_artifact_doc.get("verified_fix"):
                    extracted["verified_fix"] = str(worker_artifact_doc["verified_fix"])
                if worker_artifact_doc.get("hold_ref"):
                    extracted["hold_ref"] = str(worker_artifact_doc["hold_ref"])

        if not extracted.get("found"):
            receipt = {
                "beat": "beat2_cold_reader",
                "role": "cold_reader",
                "crew_seat": "Fresh Session",
                "status": "COLD_READ_MISS",
                "timestamp": mc.utc_now(),
                "pid": os.getpid(),
                "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "datapack_id": datapack_id,
                "datapack_source": dp_source,
                "agent_id": agent_id,
                "conversation_id": conv_id,
                "query": args.query,
                "extracted": extracted,
                "memory_search": mem_search_parsed,
                "context_search": ctx_search_parsed,
                "timings": [t.__dict__ for t in client.timings],
            }
            mc.save_receipt(Path(args.out), receipt, api_key)
            print(
                f"COLD_READ_MISS pid={os.getpid()} datapack={datapack_id} "
                f"ticket={args.ticket_id} out={args.out}"
            )
            return 1

        retrieved_code = extracted["confirmation_code"]
        retrieved_fix = extracted.get("verified_fix") or extracted["retrieved_memory_text"]
        retrieved_hold = extracted.get("hold_ref") or "retrieved-from-memory"
        applied_response = (
            f"Ticket {args.ticket_id} / Order {args.order_id} closure notice (cold-applied): "
            f"Order cancellation is confirmed under hold {retrieved_hold} with official "
            f"confirmation code {retrieved_code}. Verified fix cited from shared memory "
            f"(memory_ids={extracted['memory_ids']}, worker_artifact_hash={extracted.get('artifact_hash') or 'none'})."
        )

        cold_doc = {
            "schema": "shared_shift.cold_read_application.v1",
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "beat": "beat2_cold_reader",
            "record_type": "cold_read_application",
            "shift_id": args.shift_id,
            "timestamp_utc": mc.utc_now(),
            "cold_reader_agent_id": agent_id,
            "cold_reader_conversation_id": conv_id,
            "datapack_id": datapack_id,
            "zero_local_state": True,
            "query": args.query,
            "ticket_id": args.ticket_id,
            "order_id": args.order_id,
            "retrieved_confirmation_code": retrieved_code,
            "retrieved_hold_ref": retrieved_hold,
            "retrieved_memory_ids": extracted["memory_ids"],
            "retrieved_worker_artifact_hash": extracted.get("artifact_hash") or None,
            "worker_artifact_sha256_verified": worker_artifact_sha256_ok,
            "retrieved_fix_summary": retrieved_fix,
            "applied_closure_response": applied_response,
            "status": "APPLIED_COLD_PENDING_AUDIT",
        }
        raw_bytes, local_sha256, content_b64 = mc.encode_json_artifact(cold_doc)

        # Persist Beat 2 cold-read application across all three Meko surfaces
        art_put_raw = client.call_tool(
            "artifact_put",
            {
                "filename": f"cold_read_{args.ticket_id}.json",
                "content_base64": content_b64,
                "content_type": "application/json",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )
        art_put_parsed = mc.parse_tool_json(art_put_raw)
        cold_artifact_hash = mc.extract_artifact_hash(art_put_parsed) or local_sha256

        msg_raw = client.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "input": (
                    f"[SHIFT-COLD-READ] Fresh session cold lookup and application for "
                    f"ticket {args.ticket_id} / order {args.order_id} using query: {args.query}"
                ),
                "output": applied_response,
                "reasoning": (
                    f"Started with zero conversation history and zero local receipt files. "
                    f"Queried Meko datapack {datapack_id} via memory_search and context_search, "
                    f"recovered verified fix and official confirmation code {retrieved_code}, "
                    f"cross-checked worker artifact SHA-256 ({worker_artifact_sha256_ok}), and "
                    f"applied the fix cold."
                ),
                "plan": [
                    f"Open brand-new conversation on dedicated datapack {datapack_id}",
                    "Query Meko shared memory cold via memory_search and context_search",
                    "Cross-verify worker canonical artifact via artifact_get",
                    f"Apply retrieved fix citing {retrieved_code} and record Beat 2 trace",
                ],
                "metadata": json.dumps(
                    {
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat2_cold_reader",
                        "record_type": "cold_read_application",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "retrieved_confirmation_code": retrieved_code,
                        "cold_reader_agent_id": agent_id,
                        "cold_reader_conversation_id": conv_id,
                        "worker_artifact_hash": extracted.get("artifact_hash") or "",
                        "artifact_hash": cold_artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        msg_parsed = mc.parse_tool_json(msg_raw)

        memory_text = (
            f"[SHIFT-COLD-READ] Ticket {args.ticket_id} | Order {args.order_id} | "
            f"Cold reader ({agent_id}) retrieved verified fix from shared memory with zero "
            f"prior context and applied official confirmation code {retrieved_code} "
            f"(hold {retrieved_hold}). Source memory_ids={extracted['memory_ids']} | "
            f"worker_artifact_hash={extracted.get('artifact_hash') or 'none'} | "
            f"cold_reader_conversation_id={conv_id} | artifact_hash={cold_artifact_hash}"
        )
        mem_add_raw = client.call_tool(
            "memory_add",
            {
                "text": memory_text,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "metadata": json.dumps(
                    {
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat2_cold_reader",
                        "record_type": "cold_read_application",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "retrieved_confirmation_code": retrieved_code,
                        "cold_reader_agent_id": agent_id,
                        "cold_reader_conversation_id": conv_id,
                        "artifact_hash": cold_artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        mem_add_parsed = mc.parse_tool_json(mem_add_raw)

        receipt = {
            "beat": "beat2_cold_reader",
            "role": "cold_reader",
            "crew_seat": "Fresh Session",
            "status": "OK",
            "timestamp": mc.utc_now(),
            "pid": os.getpid(),
            "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "datapack_id": datapack_id,
            "datapack_source": dp_source,
            "agent_id": agent_id,
            "mcp_session_id": client.mcp_session_id,
            "conversation_id": conv_id,
            "query": args.query,
            "ticket_id": args.ticket_id,
            "order_id": args.order_id,
            "retrieved_confirmation_code": retrieved_code,
            "retrieved_memory_ids": extracted["memory_ids"],
            "worker_artifact_hash": extracted.get("artifact_hash") or None,
            "worker_artifact_sha256_verified": worker_artifact_sha256_ok,
            "cold_artifact_sha256_local": local_sha256,
            "cold_artifact_hash": cold_artifact_hash,
            "artifact_size_bytes": len(raw_bytes),
            "cold_doc": cold_doc,
            "memory_text_sent": memory_text,
            "initialize": init_res,
            "conversation_create": conv_parsed,
            "memory_search": mem_search_parsed,
            "context_search": ctx_search_parsed,
            "worker_artifact_get": art_get_parsed,
            "artifact_put": art_put_parsed,
            "conversation_add_message": msg_parsed,
            "memory_add": mem_add_parsed,
            "timings": [t.__dict__ for t in client.timings],
        }
        out_path = Path(args.out)
        mc.save_receipt(out_path, receipt, api_key)
        print(
            f"COLD_READ_OK pid={os.getpid()} datapack={datapack_id} conv_id={conv_id} "
            f"ticket={args.ticket_id} retrieved_code={retrieved_code} "
            f"worker_art_ok={worker_artifact_sha256_ok} elapsed_ms={receipt['elapsed_total_ms']} "
            f"out={out_path}"
        )
        return 0
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    fx = mc.SHIFT_FIXTURE
    parser = argparse.ArgumentParser(description="Shared Shift Beat 2: Cold Reader (Fresh Session)")
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--agent-id", default=fx["crew_agents"]["cold_reader"])
    parser.add_argument("--shift-id", default=fx["shift_id"])
    parser.add_argument("--ticket-id", default=fx["ticket_id"])
    parser.add_argument("--order-id", default=fx["order_id"])
    parser.add_argument(
        "--query",
        default=(
            f"{fx['ticket_id']} {fx['order_id']} verified fix cancellation "
            f"confirmation code warehouse hold"
        ),
    )
    parser.add_argument("--out", default=str(mc.DEFAULT_RECEIPTS_DIR / "receipt_cold_reader.json"))
    args = parser.parse_args(argv)
    return run_cold_reader(args)


if __name__ == "__main__":
    raise SystemExit(main())
