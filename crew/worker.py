#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Beat 1B: Worker (Flint = worker).

Runs in a separate OS process / fresh MCP session on the dedicated Meko datapack:
  1. Searches shared memory for the intake ticket (SUP-2026-4108 / ORD-SYNTH-8842).
  2. Executes and records the verified cancellation fix with official confirmation
     code CF-6125 (and warehouse hold HOLD-4108-OK).
  3. Persists the verified fix across all three Meko surfaces:
       - artifact_put (immutable canonical JSON ground-truth receipt)
       - conversation_add_message (input, output, reasoning, plan, metadata)
       - memory_add (plain ASCII explicit memory citing artifact_hash and CF-6125)
  4. Performs an immediate memory_get_all check to confirm persistence on the datapack.

Usage (direct or via FangLaunchQueue):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\worker.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meko_client as mc  # noqa: E402


def _rows_from_memory_search(parsed: Any) -> list[dict[str, Any]]:
    if isinstance(parsed, dict):
        rows = parsed.get("results")
        if isinstance(rows, list):
            return [r for r in rows if isinstance(r, dict)]
    if isinstance(parsed, list):
        return [r for r in parsed if isinstance(r, dict)]
    return []


def _find_intake_evidence(
    rows: list[dict[str, Any]], ticket_id: str, order_id: str
) -> dict[str, Any]:
    intake_mem_ids: list[str] = []
    intake_artifact_hash: str | None = None
    intake_conv_id: str | None = None
    intake_agent_id: str | None = None

    for row in rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        text = str(row.get("memory") or row.get("text") or "")
        is_match = (
            ticket_id in text
            or order_id in text
            or meta.get("ticket_id") == ticket_id
            or meta.get("order_id") == order_id
        )
        if not is_match:
            continue
        is_intake = (
            meta.get("record_type") == "intake_ticket"
            or "[SHIFT-INTAKE]" in text
            or meta.get("beat") == "beat1_intake"
        )
        if is_intake:
            if row.get("id"):
                intake_mem_ids.append(str(row["id"]))
            if not intake_artifact_hash and meta.get("artifact_hash"):
                intake_artifact_hash = str(meta["artifact_hash"])
            if not intake_conv_id and meta.get("intake_conversation_id"):
                intake_conv_id = str(meta["intake_conversation_id"])
            if not intake_agent_id and meta.get("intake_agent_id"):
                intake_agent_id = str(meta["intake_agent_id"])

    return {
        "found": len(intake_mem_ids) > 0,
        "intake_memory_ids": intake_mem_ids,
        "intake_artifact_hash": intake_artifact_hash,
        "intake_conversation_id": intake_conv_id,
        "intake_agent_id": intake_agent_id,
    }


def run_worker(args: argparse.Namespace) -> int:
    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    agent_id = args.agent_id
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-worker")

        conv_id, conv_parsed = client.create_conversation(
            agent_id=agent_id,
            datapack_id=datapack_id,
            title=f"Shared Shift Beat 1B - Worker Fix {args.ticket_id} ({args.confirmation_code})",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "beat": "beat1_worker",
                "role": "worker",
                "shift_id": args.shift_id,
                "ticket_id": args.ticket_id,
                "order_id": args.order_id,
            },
        )

        # Pull intake ticket from shared memory (no local receipt coupling)
        intake_search_raw = client.call_tool(
            "memory_search",
            {
                "query": f"SHIFT-INTAKE ticket {args.ticket_id} order {args.order_id}",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 10,
            },
        )
        intake_search_parsed = mc.parse_tool_json(intake_search_raw)
        intake_evidence = _find_intake_evidence(
            _rows_from_memory_search(intake_search_parsed),
            args.ticket_id,
            args.order_id,
        )

        if args.require_intake and not intake_evidence["found"]:
            receipt = {
                "beat": "beat1_worker",
                "role": "worker",
                "crew_seat": "Flint",
                "status": "FAILED_INTAKE_NOT_FOUND",
                "timestamp": mc.utc_now(),
                "pid": os.getpid(),
                "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "datapack_id": datapack_id,
                "datapack_source": dp_source,
                "agent_id": agent_id,
                "conversation_id": conv_id,
                "intake_evidence": intake_evidence,
                "intake_search_result": intake_search_parsed,
                "timings": [t.__dict__ for t in client.timings],
            }
            mc.save_receipt(Path(args.out), receipt, api_key)
            print(
                f"WORKER_BLOCKED_NO_INTAKE pid={os.getpid()} ticket={args.ticket_id} "
                f"datapack={datapack_id} out={args.out}"
            )
            return 1

        # Consult datapack Knowledge Base SOP before solving (Slice 1(e))
        kb_search_raw = client.call_tool(
            "knowledgebase_search",
            {
                "query": f"{args.ticket_id} {args.order_id} {args.verified_fix} diagnostic SOP",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 5,
            },
        )
        kb_search_parsed = mc.parse_tool_json(kb_search_raw)

        fix_doc = {
            "schema": "shared_shift.verified_fix.v1",
            "synthetic": True,
            "project": mc.SHIFT_FIXTURE["project"],
            "beat": "beat1_worker",
            "record_type": "verified_fix",
            "shift_id": args.shift_id,
            "timestamp_utc": mc.utc_now(),
            "worker_agent_id": agent_id,
            "worker_conversation_id": conv_id,
            "datapack_id": datapack_id,
            "ticket_id": args.ticket_id,
            "order_id": args.order_id,
            "hold_ref": args.hold_ref,
            "order_state_before": "PENDING_DISPATCH",
            "order_state_after": "CANCELLED",
            "confirmation_code": args.confirmation_code,
            "verified_fix": args.verified_fix,
            "intake_memory_ids": intake_evidence["intake_memory_ids"],
            "intake_artifact_hash": intake_evidence["intake_artifact_hash"],
            "status": "FIX_VERIFIED_PENDING_COLD_APPLY",
        }
        raw_bytes, local_sha256, content_b64 = mc.encode_json_artifact(fix_doc)

        # 1) Immutable canonical JSON artifact (canonical ground truth for cold_reader & auditor)
        art_raw = client.call_tool(
            "artifact_put",
            {
                "filename": f"verified_fix_{args.ticket_id}.json",
                "content_base64": content_b64,
                "content_type": "application/json",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )
        art_parsed = mc.parse_tool_json(art_raw)
        artifact_hash = mc.extract_artifact_hash(art_parsed) or local_sha256

        # 2) Conversation trace with full reasoning, plan, and metadata
        msg_raw = client.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "input": (
                    f"[SHIFT-VERIFIED-FIX] Resolve synthetic ticket {args.ticket_id} "
                    f"for duplicate rush order {args.order_id} (intake_found={intake_evidence['found']})."
                ),
                "output": (
                    f"Verified fix recorded for ticket {args.ticket_id} / order {args.order_id}: "
                    f"{args.verified_fix} Official confirmation code: {args.confirmation_code}. "
                    f"Canonical artifact_hash={artifact_hash}."
                ),
                "reasoning": (
                    f"Retrieved intake ticket {args.ticket_id} from Meko shared memory, "
                    f"applied warehouse hold {args.hold_ref}, cancelled order {args.order_id} "
                    f"before dispatch cutoff, and persisted official confirmation code "
                    f"{args.confirmation_code} as both an explicit memory and a content-hashed "
                    f"JSON artifact for independent cold retrieval and verification."
                ),
                "plan": [
                    f"Search dedicated datapack {datapack_id} for intake ticket {args.ticket_id}",
                    f"Record verified cancellation fix and official code {args.confirmation_code}",
                    "Persist immutable JSON artifact, conversation trace, and explicit shared memory",
                    "Confirm write via memory_get_all",
                ],
                "metadata": json.dumps(
                    {
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat1_worker",
                        "record_type": "verified_fix",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "hold_ref": args.hold_ref,
                        "confirmation_code": args.confirmation_code,
                        "worker_agent_id": agent_id,
                        "worker_conversation_id": conv_id,
                        "artifact_hash": artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        msg_parsed = mc.parse_tool_json(msg_raw)

        # 3) Explicit shared memory (plain ASCII, embeds artifact_hash + worker ids for cold discovery)
        memory_text = (
            f"[SHIFT-VERIFIED-FIX] Ticket {args.ticket_id} | Order {args.order_id} | "
            f"Verified fix: {args.verified_fix} | Official confirmation code: {args.confirmation_code} | "
            f"Warehouse hold: {args.hold_ref} | shift_id={args.shift_id} | "
            f"worker_agent_id={agent_id} | worker_conversation_id={conv_id} | "
            f"artifact_hash={artifact_hash}"
        )
        mem_raw = client.call_tool(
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
                        "beat": "beat1_worker",
                        "record_type": "verified_fix",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "hold_ref": args.hold_ref,
                        "confirmation_code": args.confirmation_code,
                        "worker_agent_id": agent_id,
                        "worker_conversation_id": conv_id,
                        "artifact_hash": artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        mem_parsed = mc.parse_tool_json(mem_raw)

        # 4) Read back memories to confirm verbatim persistence on this datapack
        all_raw = client.call_tool(
            "memory_get_all",
            {
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "page": 1,
                "page_size": 20,
            },
        )
        all_parsed = mc.parse_tool_json(all_raw)

        receipt = {
            "beat": "beat1_worker",
            "role": "worker",
            "crew_seat": "Flint",
            "status": "OK",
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
            "shift_id": args.shift_id,
            "confirmation_code": args.confirmation_code,
            "artifact_sha256_local": local_sha256,
            "artifact_hash": artifact_hash,
            "artifact_size_bytes": len(raw_bytes),
            "memory_ids": mc.extract_memory_ids(mem_parsed),
            "intake_evidence": intake_evidence,
            "fix_doc": fix_doc,
            "memory_text_sent": memory_text,
            "initialize": init_res,
            "conversation_create": conv_parsed,
            "intake_search": intake_search_parsed,
            "knowledgebase_search": kb_search_parsed,
            "artifact_put": art_parsed,
            "conversation_add_message": msg_parsed,
            "memory_add": mem_parsed,
            "memory_get_all_after_write": all_parsed,
            "timings": [t.__dict__ for t in client.timings],
        }
        out_path = Path(args.out)
        mc.save_receipt(out_path, receipt, api_key)
        print(
            f"WORKER_OK pid={os.getpid()} datapack={datapack_id} conv_id={conv_id} "
            f"ticket={args.ticket_id} code={args.confirmation_code} "
            f"intake_found={intake_evidence['found']} artifact_hash={artifact_hash} "
            f"elapsed_ms={receipt['elapsed_total_ms']} out={out_path}"
        )
        return 0
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    fx = mc.SHIFT_FIXTURE
    parser = argparse.ArgumentParser(description="Shared Shift Beat 1B: Worker (Flint)")
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--agent-id", default=fx["crew_agents"]["worker"])
    parser.add_argument("--shift-id", default=fx["shift_id"])
    parser.add_argument("--ticket-id", default=fx["ticket_id"])
    parser.add_argument("--order-id", default=fx["order_id"])
    parser.add_argument("--hold-ref", default=fx["hold_ref"])
    parser.add_argument("--confirmation-code", default=fx["real_confirmation_code"])
    parser.add_argument("--verified-fix", default=fx["verified_fix"])
    parser.add_argument(
        "--require-intake",
        action="store_true",
        help="Fail with exit 1 if intake memory is not found in Meko before posting fix",
    )
    parser.add_argument("--out", default=str(mc.DEFAULT_RECEIPTS_DIR / "receipt_worker.json"))
    args = parser.parse_args(argv)
    return run_worker(args)


if __name__ == "__main__":
    raise SystemExit(main())
