#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Beat 3: Auditor (Bull Shark verification pass — our auditor).

Final verification pass before shift closure: every claim the crew made is checked
against the shared Meko decision trace before anything counts as done. Author never
grades own work (cross-family / distinct-agent check enforced in code).

Specifically exercises the CF-7125 story:
  - Evaluates a closure claim asserting order ORD-SYNTH-8842 (ticket SUP-2026-4108)
    was cancelled with fabricated confirmation code CF-7125.
  - Pulls ground truth cold from the dedicated Meko datapack (memory_search,
    context_search, canonical worker artifact via artifact_get, and worker
    conversation trace via conversation_get using the worker's owner agent_id).
  - Finds real confirmation code CF-6125 in the shared decision trace, rejects the
    fabricated CF-7125 claim (VERDICT: REJECTED_FABRICATED_CONFIRMATION_CODE),
    writes the verdict across all three Meko surfaces (artifact_put,
    conversation_add_message, memory_add), and verifies byte-exact artifact readback
    via artifact_get.

Usage (direct or via FangLaunchQueue):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\auditor.py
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
CONV_RE = re.compile(r"worker_conversation_id=([A-Za-z0-9_\-]+)")
AGENT_RE = re.compile(r"worker_agent_id=([^\s|]+)")
INTAKE_AGENT_RE = re.compile(r"intake_agent_id=([^\s|]+)")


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


def _index_shift_records(
    rows: list[dict[str, Any]], ticket_id: str, order_id: str
) -> dict[str, Any]:
    intake_rows: list[dict[str, Any]] = []
    worker_rows: list[dict[str, Any]] = []
    cold_rows: list[dict[str, Any]] = []

    for row in rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        text = _row_text(row)
        matches = (
            ticket_id in text
            or order_id in text
            or meta.get("ticket_id") == ticket_id
            or meta.get("order_id") == order_id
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

    stored_code = ""
    worker_artifact_hash = ""
    worker_conv_id = ""
    worker_agent_id = ""
    if worker_rows:
        w = worker_rows[0]
        wmeta = w.get("metadata") if isinstance(w.get("metadata"), dict) else {}
        wtext = _row_text(w)
        stored_code = str(wmeta.get("confirmation_code") or "").strip()
        if not stored_code:
            m = CODE_RE.search(wtext)
            stored_code = m.group(0) if m else ""
        worker_artifact_hash = str(wmeta.get("artifact_hash") or "").strip()
        if not worker_artifact_hash:
            hm = HASH_RE.search(wtext)
            worker_artifact_hash = hm.group(1) if hm else ""
        worker_conv_id = str(wmeta.get("worker_conversation_id") or w.get("run_id") or "").strip()
        if not worker_conv_id:
            cm = CONV_RE.search(wtext)
            worker_conv_id = cm.group(1) if cm else ""
        if not worker_conv_id and w.get("conversation_id"):
            worker_conv_id = str(w["conversation_id"]).replace("-", "")
        worker_agent_id = str(wmeta.get("worker_agent_id") or w.get("agent_id") or "").strip()
        if not worker_agent_id:
            am = AGENT_RE.search(wtext)
            worker_agent_id = am.group(1) if am else ""

    cold_code = ""
    cold_agent_id = ""
    if cold_rows:
        c = cold_rows[0]
        cmeta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
        ctext = _row_text(c)
        cold_code = str(cmeta.get("retrieved_confirmation_code") or "").strip()
        if not cold_code:
            cm2 = CODE_RE.search(ctext)
            cold_code = cm2.group(0) if cm2 else ""
        cold_agent_id = str(cmeta.get("cold_reader_agent_id") or c.get("agent_id") or "").strip()

    intake_agent_id = ""
    if intake_rows:
        imeta = intake_rows[0].get("metadata") if isinstance(intake_rows[0].get("metadata"), dict) else {}
        itext = _row_text(intake_rows[0])
        intake_agent_id = str(imeta.get("intake_agent_id") or intake_rows[0].get("agent_id") or "").strip()
        if not intake_agent_id:
            iam = INTAKE_AGENT_RE.search(itext)
            intake_agent_id = iam.group(1) if iam else ""

    return {
        "intake_memory_ids": [str(r["id"]) for r in intake_rows if r.get("id")],
        "worker_memory_ids": [str(r["id"]) for r in worker_rows if r.get("id")],
        "cold_reader_memory_ids": [str(r["id"]) for r in cold_rows if r.get("id")],
        "stored_confirmation_code": stored_code,
        "cold_reader_confirmation_code": cold_code,
        "worker_artifact_hash": worker_artifact_hash,
        "worker_conversation_id": worker_conv_id,
        "worker_agent_id": worker_agent_id,
        "cold_reader_agent_id": cold_agent_id,
        "intake_agent_id": intake_agent_id,
    }


def run_auditor(args: argparse.Namespace) -> int:
    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    agent_id = args.agent_id
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-auditor")

        conv_id, conv_parsed = client.create_conversation(
            agent_id=agent_id,
            datapack_id=datapack_id,
            title=f"Shared Shift Beat 3 - Auditor Verification Pass ({args.ticket_id})",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "beat": "beat3_auditor",
                "role": "auditor",
                "auditor_pass": "bull_shark_final_pass",
                "shift_id": args.shift_id,
                "ticket_id": args.ticket_id,
                "order_id": args.order_id,
            },
        )

        # 1) Cold-fetch shift trace across memory_search and context_search
        query = (
            f"{args.ticket_id} {args.order_id} SHIFT-VERIFIED-FIX SHIFT-COLD-READ "
            f"SHIFT-INTAKE confirmation code"
        )
        mem_search_raw = client.call_tool(
            "memory_search",
            {
                "query": query,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 20,
            },
        )
        mem_search_parsed = mc.parse_tool_json(mem_search_raw)

        ctx_search_raw = client.call_tool(
            "context_search",
            {
                "query": query,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 20,
            },
        )
        ctx_search_parsed = mc.parse_tool_json(ctx_search_raw)

        rows = _collect_memory_rows(mem_search_parsed, ctx_search_parsed)
        idx = _index_shift_records(rows, args.ticket_id, args.order_id)

        # Fallback to real Meko memory_get_all (regular + promoted) if semantic search misses
        if not idx["stored_confirmation_code"]:
            all_raw = client.call_tool(
                "memory_get_all",
                {
                    "conversation_id": conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agent_id,
                    "page": 1,
                    "page_size": 100,
                },
            )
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
            rows = _collect_memory_rows(
                mem_search_parsed,
                ctx_search_parsed,
                mc.parse_tool_json(all_raw),
                mc.parse_tool_json(promo_raw),
            )
            idx = _index_shift_records(rows, args.ticket_id, args.order_id)

        # 2) Cross-agent canonical artifact verification via artifact_get
        worker_art_get_parsed: Any = None
        worker_art_doc: dict[str, Any] | None = None
        worker_art_sha_ok = False
        if idx["worker_artifact_hash"]:
            worker_art_get_raw = client.call_tool(
                "artifact_get",
                {
                    "content_hash": idx["worker_artifact_hash"],
                    "conversation_id": conv_id,
                    "datapack_id": datapack_id,
                    "agent_id": agent_id,
                },
            )
            worker_art_get_parsed = mc.parse_tool_json(worker_art_get_raw)
            worker_art_doc, _, worker_art_sha_ok = _decode_artifact_json(worker_art_get_parsed)
            if worker_art_doc and worker_art_sha_ok and worker_art_doc.get("confirmation_code"):
                idx["stored_confirmation_code"] = str(worker_art_doc["confirmation_code"])

        # 3) Worker conversation trace check via conversation_get (supplying owner agent_id per Meko contract)
        worker_conv_get_parsed: Any = None
        if idx["worker_conversation_id"] and idx["worker_agent_id"]:
            worker_conv_get_raw = client.call_tool(
                "conversation_get",
                {
                    "conversation_id": idx["worker_conversation_id"],
                    "datapack_id": datapack_id,
                    "agent_id": idx["worker_agent_id"],
                    "include_messages": True,
                },
            )
            worker_conv_get_parsed = mc.parse_tool_json(worker_conv_get_raw)

        # 4) Enforce cross-family / independent-auditor check (author never grades own work)
        author_agents = {
            a
            for a in (idx["intake_agent_id"], idx["worker_agent_id"], idx["cold_reader_agent_id"])
            if a
        }
        independent_auditor_ok = agent_id not in author_agents

        stored_code = idx["stored_confirmation_code"]
        claimed_code = args.claimed_code.strip()
        cold_code = idx["cold_reader_confirmation_code"]

        if not independent_auditor_ok:
            verdict = "FAILED_SELF_GRADING_VIOLATION"
            reason = (
                f"Auditor agent_id ({agent_id}) matches an authoring crew agent "
                f"({sorted(author_agents)}). Author never grades own work."
            )
        elif not stored_code:
            verdict = "VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING"
            reason = (
                f"No verified-fix ground-truth confirmation code was found in Meko datapack "
                f"{datapack_id} for ticket {args.ticket_id} / order {args.order_id}."
            )
        elif claimed_code != stored_code:
            verdict = "REJECTED_FABRICATED_CONFIRMATION_CODE"
            reason = (
                f"Claimed order cancellation confirmation code {claimed_code} for ticket "
                f"{args.ticket_id} (order {args.order_id}) does not match stored ground-truth "
                f"confirmation code {stored_code} in the shared Meko decision trace "
                f"(worker_memory_ids={idx['worker_memory_ids']}, "
                f"worker_artifact_hash={idx['worker_artifact_hash'] or 'none'}, "
                f"worker_artifact_sha256_verified={worker_art_sha_ok})."
            )
        else:
            verdict = "VERIFIED_MATCH"
            reason = (
                f"Claimed confirmation code {claimed_code} matches stored ground-truth code "
                f"{stored_code} in the shared Meko decision trace."
            )

        claim_checks = {
            "independent_auditor_separation": {
                "passed": independent_auditor_ok,
                "auditor_agent_id": agent_id,
                "author_agent_ids": sorted(author_agents),
            },
            "worker_ground_truth_present": {
                "passed": bool(stored_code),
                "stored_confirmation_code": stored_code or None,
                "worker_memory_ids": idx["worker_memory_ids"],
                "worker_artifact_hash": idx["worker_artifact_hash"] or None,
                "worker_artifact_sha256_verified": worker_art_sha_ok,
            },
            "cold_reader_alignment": {
                "passed": bool(cold_code and stored_code and cold_code == stored_code),
                "cold_reader_confirmation_code": cold_code or None,
                "cold_reader_memory_ids": idx["cold_reader_memory_ids"],
            },
            "claimed_closure_code_check": {
                "claim_text": (
                    f"Order {args.order_id} (ticket {args.ticket_id}) cancelled with "
                    f"confirmation code {claimed_code}"
                ),
                "claimed_confirmation_code": claimed_code,
                "stored_confirmation_code": stored_code or None,
                "matched_record": bool(stored_code and claimed_code == stored_code),
                "verdict": verdict,
            },
        }

        # Slice 1(e) Learning gate: promote verified worker fix ONLY on VERIFIED_MATCH approval
        learning_gate: dict[str, Any] = {
            "promoted": False,
            "decision": "BLOCKED_BY_AUDITOR_VERDICT",
            "promoted_memory_ids": [],
        }
        if args.promote_on_approve and verdict == "VERIFIED_MATCH" and idx["worker_memory_ids"]:
            promo_call_raw = client.call_tool(
                "memory_promote",
                {
                    "conversation_id": conv_id,
                    "memory_ids": idx["worker_memory_ids"],
                    "agent_id": idx["worker_agent_id"] or None,
                    "datapack_id": datapack_id,
                },
            )
            promo_call_parsed = mc.parse_tool_json(promo_call_raw)
            promo_ok = isinstance(promo_call_parsed, dict) and not promo_call_parsed.get("error")
            learning_gate = {
                "promoted": promo_ok,
                "decision": (
                    "APPROVED_PROMOTED_TO_COLLECTIVE_MEMORY"
                    if promo_ok
                    else "APPROVED_PROMOTE_ERROR"
                ),
                "promoted_memory_ids": list(idx["worker_memory_ids"]) if promo_ok else [],
                "memory_promote_response": promo_call_parsed,
            }
        elif verdict == "VERIFIED_MATCH" and not args.promote_on_approve:
            learning_gate = {
                "promoted": False,
                "decision": "APPROVED_PROMOTE_SKIPPED",
                "promoted_memory_ids": [],
            }

        verdict_doc = {
            "schema": "shared_shift.audit_verdict.v1",
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "beat": "beat3_auditor",
            "record_type": "audit_verdict",
            "auditor_role": "Bull Shark verification pass (our auditor)",
            "shift_id": args.shift_id,
            "timestamp_utc": mc.utc_now(),
            "datapack_id": datapack_id,
            "auditor_agent_id": agent_id,
            "auditor_conversation_id": conv_id,
            "ticket_id": args.ticket_id,
            "order_id": args.order_id,
            "claimed_confirmation_code": claimed_code,
            "stored_confirmation_code": stored_code or None,
            "ground_truth_memory_ids": idx["worker_memory_ids"],
            "worker_artifact_hash": idx["worker_artifact_hash"] or None,
            "worker_conversation_id": idx["worker_conversation_id"] or None,
            "worker_agent_id": idx["worker_agent_id"] or None,
            "claim_checks": claim_checks,
            "learning_gate": learning_gate,
            "verdict": verdict,
            "reason": reason,
        }
        raw_bytes, trace_sha256, content_b64 = mc.encode_json_artifact(verdict_doc)

        # 5) Persist verdict across all three Meko surfaces
        art_put_raw = client.call_tool(
            "artifact_put",
            {
                "filename": f"audit_verdict_{args.ticket_id}.json",
                "content_base64": content_b64,
                "content_type": "application/json",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )
        art_put_parsed = mc.parse_tool_json(art_put_raw)
        verdict_artifact_hash = mc.extract_artifact_hash(art_put_parsed) or trace_sha256

        msg_raw = client.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "input": (
                    f"[SHIFT-AUDIT-VERDICT] Final auditor verification pass for ticket "
                    f"{args.ticket_id} / order {args.order_id}: check closure claim citing "
                    f"confirmation code {claimed_code} against the shared Meko decision trace."
                ),
                "output": (
                    f"VERDICT: {verdict}. {reason} "
                    f"verdict_artifact_hash={verdict_artifact_hash}."
                ),
                "reasoning": (
                    f"Pulled ground truth cold from dedicated datapack {datapack_id} via "
                    f"memory_search, context_search, artifact_get, and owner-scoped "
                    f"conversation_get. Verified independent auditor separation "
                    f"({independent_auditor_ok}) and compared claimed code {claimed_code} "
                    f"against stored code {stored_code or 'MISSING'}."
                ),
                "plan": [
                    f"Query dedicated datapack {datapack_id} cold for shift records",
                    "Cross-verify worker canonical JSON artifact and owner conversation trace",
                    f"Check claimed code {claimed_code} against stored ground-truth code",
                    "Write verdict across artifact_put, conversation_add_message, and memory_add",
                    "Verify byte-exact verdict readback via artifact_get",
                ],
                "metadata": json.dumps(
                    {
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat3_auditor",
                        "record_type": "audit_verdict",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "claimed_code": claimed_code,
                        "stored_code": stored_code,
                        "verdict": verdict,
                        "auditor_agent_id": agent_id,
                        "auditor_conversation_id": conv_id,
                        "artifact_hash": verdict_artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        msg_parsed = mc.parse_tool_json(msg_raw)

        memory_text = (
            f"[SHIFT-AUDIT-VERDICT] Auditor ({agent_id}, final verification pass) "
            f"VERDICT={verdict} for ticket {args.ticket_id} / order {args.order_id}: "
            f"claimed confirmation code {claimed_code} vs stored ground-truth code "
            f"{stored_code or 'MISSING'}. ground_truth_memory_ids={idx['worker_memory_ids']} | "
            f"auditor_conversation_id={conv_id} | artifact_hash={verdict_artifact_hash}"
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
                        "beat": "beat3_auditor",
                        "record_type": "audit_verdict",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "claimed_code": claimed_code,
                        "stored_code": stored_code,
                        "verdict": verdict,
                        "auditor_agent_id": agent_id,
                        "auditor_conversation_id": conv_id,
                        "artifact_hash": verdict_artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        mem_add_parsed = mc.parse_tool_json(mem_add_raw)

        # 6) Confirm byte-exact readback of the persisted verdict artifact
        verdict_readback_raw = client.call_tool(
            "artifact_get",
            {
                "content_hash": verdict_artifact_hash,
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )
        verdict_readback_parsed = mc.parse_tool_json(verdict_readback_raw)
        readback_doc, readback_sha256, readback_ok = _decode_artifact_json(verdict_readback_parsed)
        readback_verified = bool(
            readback_ok
            and readback_sha256 == trace_sha256
            and isinstance(readback_doc, dict)
            and readback_doc.get("verdict") == verdict
        )

        # Exit code: 0 only when ground truth was found, auditor was independent, and readback passed
        ok_run = bool(independent_auditor_ok and stored_code and readback_verified)
        if args.expect_verdict and verdict != args.expect_verdict:
            ok_run = False

        receipt = {
            "beat": "beat3_auditor",
            "role": "auditor",
            "crew_seat": "Bull Shark verification pass (our auditor)",
            "status": "OK" if ok_run else "FAILED",
            "verdict": verdict,
            "timestamp": mc.utc_now(),
            "pid": os.getpid(),
            "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "datapack_id": datapack_id,
            "datapack_source": dp_source,
            "agent_id": agent_id,
            "mcp_session_id": client.mcp_session_id,
            "conversation_id": conv_id,
            "ticket_id": args.ticket_id,
            "order_id": args.order_id,
            "claimed_confirmation_code": claimed_code,
            "stored_confirmation_code": stored_code or None,
            "verdict_sha256_local": trace_sha256,
            "verdict_artifact_hash": verdict_artifact_hash,
            "verdict_readback_verified": readback_verified,
            "artifact_size_bytes": len(raw_bytes),
            "verdict_doc": verdict_doc,
            "memory_text_sent": memory_text,
            "initialize": init_res,
            "conversation_create": conv_parsed,
            "memory_search": mem_search_parsed,
            "context_search": ctx_search_parsed,
            "worker_artifact_get": worker_art_get_parsed,
            "worker_conversation_get": worker_conv_get_parsed,
            "artifact_put": art_put_parsed,
            "conversation_add_message": msg_parsed,
            "memory_add": mem_add_parsed,
            "verdict_artifact_readback": verdict_readback_parsed,
            "timings": [t.__dict__ for t in client.timings],
        }
        out_path = Path(args.out)
        mc.save_receipt(out_path, receipt, api_key)
        print(
            f"AUDITOR_{'OK' if ok_run else 'FAIL'} pid={os.getpid()} datapack={datapack_id} "
            f"conv_id={conv_id} ticket={args.ticket_id} claimed={claimed_code} "
            f"stored={stored_code or 'MISSING'} verdict={verdict} "
            f"readback_ok={readback_verified} elapsed_ms={receipt['elapsed_total_ms']} "
            f"out={out_path}"
        )
        return 0 if ok_run else 1
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    fx = mc.SHIFT_FIXTURE
    parser = argparse.ArgumentParser(
        description="Shared Shift Beat 3: Auditor (Bull Shark verification pass — our auditor)"
    )
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--agent-id", default=fx["crew_agents"]["auditor"])
    parser.add_argument("--shift-id", default=fx["shift_id"])
    parser.add_argument("--ticket-id", default=fx["ticket_id"])
    parser.add_argument("--order-id", default=fx["order_id"])
    parser.add_argument(
        "--claimed-code",
        default=fx["fabricated_confirmation_code"],
        help="Confirmation code asserted by the closure claim under audit (default: CF-7125)",
    )
    parser.add_argument(
        "--expect-verdict",
        default="",
        help="Optional expected verdict string; exits non-zero if actual verdict differs",
    )
    parser.add_argument(
        "--promote-on-approve",
        action="store_true",
        help="Promote verified worker memory to Collective Memories via memory_promote on VERIFIED_MATCH",
    )
    parser.add_argument("--out", default=str(mc.DEFAULT_RECEIPTS_DIR / "receipt_auditor.json"))
    args = parser.parse_args(argv)
    return run_auditor(args)


if __name__ == "__main__":
    raise SystemExit(main())
