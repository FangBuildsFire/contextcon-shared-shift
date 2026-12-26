#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Beat 1A: Intake (Fang = intake).

Takes a synthetic support ticket and records it into the dedicated Meko datapack
across three surfaces:
  1. Immutable JSON artifact (artifact_put) — canonical intake ticket payload
  2. Conversation trace (conversation_create + conversation_add_message)
  3. Explicit shared memory (memory_add) — cold-discoverable by downstream crew

Usage (direct or via FangLaunchQueue):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\intake.py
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


def build_intake_doc(
    *,
    shift_id: str,
    ticket_id: str,
    order_id: str,
    account_id: str,
    item: str,
    symptom: str,
    agent_id: str,
    conversation_id: str,
    datapack_id: str,
) -> dict[str, Any]:
    return {
        "schema": "shared_shift.intake_ticket.v1",
        "synthetic": True,
        "project": mc.SHIFT_FIXTURE["project"],
        "beat": "beat1_intake",
        "shift_id": shift_id,
        "timestamp_utc": mc.utc_now(),
        "intake_agent_id": agent_id,
        "intake_conversation_id": conversation_id,
        "datapack_id": datapack_id,
        "ticket_id": ticket_id,
        "order_id": order_id,
        "account_id": account_id,
        "item": item,
        "symptom": symptom,
        "status": "OPEN_PENDING_WORKER",
    }


def run_intake(args: argparse.Namespace) -> int:
    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    agent_id = args.agent_id
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-intake")

        conv_id, conv_parsed = client.create_conversation(
            agent_id=agent_id,
            datapack_id=datapack_id,
            title=f"Shared Shift Beat 1A - Intake {args.ticket_id} ({args.order_id})",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "beat": "beat1_intake",
                "role": "intake",
                "shift_id": args.shift_id,
                "ticket_id": args.ticket_id,
                "order_id": args.order_id,
            },
        )

        # 0) Consult Knowledge Base SOP before logging & handing off ticket (Slice 1(e))
        kb_search_raw = client.call_tool(
            "knowledgebase_search",
            {
                "query": f"{args.item} {args.symptom} triage SOP",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": 3,
            },
        )
        kb_search_parsed = mc.parse_tool_json(kb_search_raw)

        intake_doc = build_intake_doc(
            shift_id=args.shift_id,
            ticket_id=args.ticket_id,
            order_id=args.order_id,
            account_id=args.account_id,
            item=args.item,
            symptom=args.symptom,
            agent_id=agent_id,
            conversation_id=conv_id,
            datapack_id=datapack_id,
        )
        intake_doc["knowledgebase_consulted"] = True
        raw_bytes, local_sha256, content_b64 = mc.encode_json_artifact(intake_doc)

        # 1) Immutable canonical JSON artifact first so its SHA-256 can be cited in memory & trace
        art_raw = client.call_tool(
            "artifact_put",
            {
                "filename": f"intake_{args.ticket_id}.json",
                "content_base64": content_b64,
                "content_type": "application/json",
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )
        art_parsed = mc.parse_tool_json(art_raw)
        artifact_hash = mc.extract_artifact_hash(art_parsed) or local_sha256

        # 2) Conversation trace with reasoning + plan + metadata
        msg_raw = client.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conv_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "input": (
                    f"[SHIFT-INTAKE] New synthetic support ticket {args.ticket_id} "
                    f"for order {args.order_id} (account {args.account_id}, item: {args.item}): "
                    f"{args.symptom}"
                ),
                "output": (
                    f"Logged ticket {args.ticket_id} for order {args.order_id} with status "
                    f"OPEN_PENDING_WORKER on shared datapack {datapack_id}. "
                    f"Canonical intake artifact_hash={artifact_hash}. Handed off to worker."
                ),
                "reasoning": (
                    "Intake captures the raw synthetic support ticket verbatim into shared memory "
                    "and an immutable JSON artifact before worker dispatch so downstream crew "
                    "members can retrieve the ticket cold."
                ),
                "plan": [
                    f"Open intake conversation on dedicated datapack {datapack_id}",
                    f"Persist canonical intake artifact for {args.ticket_id} ({args.order_id})",
                    "Write explicit shared memory record for worker pickup",
                ],
                "metadata": json.dumps(
                    {
                        "project": mc.SHIFT_FIXTURE["project"],
                        "synthetic": True,
                        "beat": "beat1_intake",
                        "record_type": "intake_ticket",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "status": "OPEN_PENDING_WORKER",
                        "intake_agent_id": agent_id,
                        "intake_conversation_id": conv_id,
                        "artifact_hash": artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        msg_parsed = mc.parse_tool_json(msg_raw)

        # 3) Explicit shared memory (plain ASCII to avoid auto-extraction mojibake)
        memory_text = (
            f"[SHIFT-INTAKE] Ticket {args.ticket_id} | Order {args.order_id} | "
            f"Account {args.account_id} | Item: {args.item} | Symptom: {args.symptom} | "
            f"Status: OPEN_PENDING_WORKER | shift_id={args.shift_id} | "
            f"intake_agent_id={agent_id} | intake_conversation_id={conv_id} | "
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
                        "beat": "beat1_intake",
                        "record_type": "intake_ticket",
                        "shift_id": args.shift_id,
                        "ticket_id": args.ticket_id,
                        "order_id": args.order_id,
                        "status": "OPEN_PENDING_WORKER",
                        "intake_agent_id": agent_id,
                        "intake_conversation_id": conv_id,
                        "artifact_hash": artifact_hash,
                    },
                    ensure_ascii=True,
                ),
            },
        )
        mem_parsed = mc.parse_tool_json(mem_raw)

        receipt = {
            "beat": "beat1_intake",
            "role": "intake",
            "crew_seat": "Fang",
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
            "artifact_sha256_local": local_sha256,
            "artifact_hash": artifact_hash,
            "artifact_size_bytes": len(raw_bytes),
            "memory_ids": mc.extract_memory_ids(mem_parsed),
            "intake_doc": intake_doc,
            "memory_text_sent": memory_text,
            "initialize": init_res,
            "conversation_create": conv_parsed,
            "knowledgebase_search": kb_search_parsed,
            "artifact_put": art_parsed,
            "conversation_add_message": msg_parsed,
            "memory_add": mem_parsed,
            "timings": [t.__dict__ for t in client.timings],
        }
        out_path = Path(args.out)
        mc.save_receipt(out_path, receipt, api_key)
        print(
            f"INTAKE_OK pid={os.getpid()} datapack={datapack_id} conv_id={conv_id} "
            f"ticket={args.ticket_id} order={args.order_id} artifact_hash={artifact_hash} "
            f"elapsed_ms={receipt['elapsed_total_ms']} out={out_path}"
        )
        return 0
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    fx = mc.SHIFT_FIXTURE
    parser = argparse.ArgumentParser(description="Shared Shift Beat 1A: Intake (Fang)")
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--agent-id", default=fx["crew_agents"]["intake"])
    parser.add_argument("--shift-id", default=fx["shift_id"])
    parser.add_argument("--ticket-id", default=fx["ticket_id"])
    parser.add_argument("--order-id", default=fx["order_id"])
    parser.add_argument("--account-id", default=fx["account_id"])
    parser.add_argument("--item", default=fx["item"])
    parser.add_argument("--symptom", default=fx["symptom"])
    parser.add_argument("--out", default=str(mc.DEFAULT_RECEIPTS_DIR / "receipt_intake.json"))
    args = parser.parse_args(argv)
    return run_intake(args)


if __name__ == "__main__":
    raise SystemExit(main())
