#!/usr/bin/env python3
"""
ContextCon ("Shared Shift") — Slice 1(e) Knowledge Base Setup & Playbook Uploader.

Uploads the synthetic support operations playbook (support_playbook_synthetic.md)
to the dedicated Meko datapack's Knowledge Base via Meko MCP:
  1. Verifies S3 reachability (per Meko knowledgebase_upload_document contract; skipped on loopback).
  2. Calls knowledgebase_upload_document with exact size, SHA-256 content_hash, and
     content_head_base64 (first 3072 bytes or whole file if shorter).
  3. If not already_uploaded, POSTs multipart/form-data to the returned presigned S3 URL
     with all returned `fields` in exact order and `file` as the final form field (never
     sending the Meko Bearer token to S3).
  4. Polls knowledgebase_document_status until indexing reaches a terminal state (or bounded timeout).
  5. Runs a verification knowledgebase_search probe and records datapack_describe + receipt.

Entry point (dispatched by Fang via FangLaunchQueue, or imported by shift_runner.py):
  python C:\\ProgramData\\Fang\\contextcon-build\\crew\\setup_knowledgebase.py
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meko_client as mc  # noqa: E402

CREW_DIR = Path(__file__).resolve().parent
DEFAULT_PLAYBOOK_PATH = CREW_DIR / "fixtures" / "support_playbook_synthetic.md"
DEFAULT_KB_RECEIPT = mc.BUILD_DIR / "receipt_knowledgebase.json"

TERMINAL_SUCCESS_STATES = {"indexed", "completed", "ready", "active", "processed", "done", "succeeded"}
TERMINAL_FAILURE_STATES = {"failed", "error", "rejected", "invalid"}


def _is_loopback_endpoint(endpoint: str) -> bool:
    host = (urlparse(endpoint).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def check_s3_reachability(timeout_s: float = 10.0) -> tuple[bool, int | None, str | None]:
    """Per Meko contract: any HTTP status from https://s3.amazonaws.com confirms reachability."""
    try:
        resp = requests.head("https://s3.amazonaws.com", timeout=timeout_s)
        return True, resp.status_code, None
    except Exception as exc:
        return False, None, str(exc)


def _extract_doc_state(status_parsed: Any) -> str:
    if not isinstance(status_parsed, dict):
        return ""
    for k in ("state", "status", "indexing_status", "stage"):
        val = status_parsed.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip().lower()
    doc = status_parsed.get("document")
    if isinstance(doc, dict):
        for k in ("state", "status", "indexing_status", "stage"):
            val = doc.get(k)
            if isinstance(val, str) and val.strip():
                return val.strip().lower()
    return ""


def _extract_kb_hits(search_parsed: Any) -> list[dict[str, Any]]:
    if isinstance(search_parsed, list):
        return [x for x in search_parsed if isinstance(x, dict)]
    if isinstance(search_parsed, dict):
        for k in ("results", "chunks", "documents", "matches", "items"):
            val = search_parsed.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
            if isinstance(val, dict):
                kb = val.get("knowledge_base")
                if isinstance(kb, list):
                    return [x for x in kb if isinstance(x, dict)]
    return []


def ensure_playbook_uploaded(
    client: mc.MekoStreamableHTTPClient,
    *,
    datapack_id: str,
    conversation_id: str,
    agent_id: str,
    playbook_path: Path = DEFAULT_PLAYBOOK_PATH,
    poll_interval_s: float = 5.0,
    poll_timeout_s: float = 120.0,
    verify_query: str = "order_cancellation_cutoff CP-200 dock_scan warehouse hold SOP",
) -> dict[str, Any]:
    """
    Idempotently upload the synthetic support playbook to the datapack Knowledge Base,
    poll knowledgebase_document_status until indexed, and run a verification search probe.
    """
    t0 = time.perf_counter()
    if not playbook_path.exists():
        raise FileNotFoundError(f"Playbook file not found: {playbook_path}")

    raw_bytes = playbook_path.read_bytes()
    size = len(raw_bytes)
    content_hash = mc.sha256_bytes(raw_bytes)
    head_bytes = raw_bytes[:3072]
    head_b64 = base64.b64encode(head_bytes).decode("ascii")

    is_loopback = _is_loopback_endpoint(client.endpoint)
    s3_check: dict[str, Any]
    if is_loopback:
        s3_check = {"skipped_loopback": True, "reachable": True, "http_status": 200}
    else:
        ok_s3, s3_code, s3_err = check_s3_reachability(timeout_s=10.0)
        s3_check = {
            "skipped_loopback": False,
            "reachable": ok_s3,
            "http_status": s3_code,
            "error": s3_err,
        }
        if not ok_s3:
            return {
                "ok": False,
                "status": "BLOCKED_S3_UNREACHABLE",
                "playbook_path": str(playbook_path),
                "filename": playbook_path.name,
                "size_bytes": size,
                "content_hash": content_hash,
                "s3_reachability_check": s3_check,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

    up_raw = client.call_tool(
        "knowledgebase_upload_document",
        {
            "filename": playbook_path.name,
            "size": size,
            "content_hash": content_hash,
            "conversation_id": conversation_id,
            "content_head_base64": head_b64,
            "datapack_id": datapack_id,
            "agent_id": agent_id,
        },
    )
    up_parsed = mc.parse_tool_json(up_raw)
    if not isinstance(up_parsed, dict):
        return {
            "ok": False,
            "status": "UPLOAD_INIT_UNEXPECTED_RESPONSE",
            "upload_init_response": up_parsed,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    if up_parsed.get("error"):
        return {
            "ok": False,
            "status": "UPLOAD_INIT_ERROR",
            "playbook_path": str(playbook_path),
            "filename": playbook_path.name,
            "size_bytes": size,
            "content_hash": content_hash,
            "s3_reachability_check": s3_check,
            "upload_init_response": up_parsed,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    already_uploaded = bool(up_parsed.get("already_uploaded"))
    upload_url = str(up_parsed.get("url") or "").strip()
    fields = up_parsed.get("fields") if isinstance(up_parsed.get("fields"), dict) else {}
    doc_key = str(
        up_parsed.get("key")
        or up_parsed.get("document_key")
        or fields.get("key")
        or ""
    ).strip()

    s3_post_result: dict[str, Any] = {
        "performed": False,
        "already_uploaded": already_uploaded,
        "http_status": None,
        "ok": already_uploaded,
    }

    if not already_uploaded and upload_url:
        # Preserve exact `fields` order and place `file` strictly last; NEVER send Meko API key to S3.
        file_mime = next(
            (
                str(v).strip()
                for k, v in fields.items()
                if str(k).lower() == "content-type" and str(v).strip()
            ),
            "text/markdown",
        )
        multipart_items: list[tuple[str, tuple[str | None, Any] | tuple[str, bytes, str]]] = [
            (str(k), (None, str(v))) for k, v in fields.items()
        ]
        multipart_items.append(("file", (playbook_path.name, raw_bytes, file_mime)))
        t_post = time.perf_counter()
        resp = requests.post(upload_url, files=multipart_items, timeout=60.0)
        s3_post_ok = 200 <= resp.status_code < 300
        s3_post_result = {
            "performed": True,
            "already_uploaded": False,
            "http_status": resp.status_code,
            "ok": s3_post_ok,
            "elapsed_ms": round((time.perf_counter() - t_post) * 1000.0, 2),
            "error_preview": None if s3_post_ok else resp.text[:300],
        }
        if not s3_post_ok:
            return {
                "ok": False,
                "status": "S3_POST_FAILED",
                "playbook_path": str(playbook_path),
                "filename": playbook_path.name,
                "size_bytes": size,
                "content_hash": content_hash,
                "document_key": doc_key or None,
                "s3_reachability_check": s3_check,
                "upload_init_response": {
                    k: v for k, v in up_parsed.items() if k not in ("url", "fields")
                },
                "s3_post": s3_post_result,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

    # Poll knowledgebase_document_status until terminal or timeout
    status_polls: list[dict[str, Any]] = []
    final_state = ""
    last_status_parsed: Any = None
    if doc_key:
        deadline = time.perf_counter() + max(0.0, poll_timeout_s)
        attempt = 0
        while True:
            attempt += 1
            st_raw = client.call_tool(
                "knowledgebase_document_status",
                {
                    "document_key": doc_key,
                    "conversation_id": conversation_id,
                    "datapack_id": datapack_id,
                    "agent_id": agent_id,
                },
            )
            last_status_parsed = mc.parse_tool_json(st_raw)
            final_state = _extract_doc_state(last_status_parsed)
            status_polls.append(
                {
                    "attempt": attempt,
                    "state": final_state or "unknown",
                    "timestamp_utc": mc.utc_now(),
                }
            )
            if final_state in TERMINAL_SUCCESS_STATES or final_state in TERMINAL_FAILURE_STATES:
                break
            if time.perf_counter() >= deadline:
                break
            if poll_interval_s > 0:
                time.sleep(min(poll_interval_s, max(0.0, deadline - time.perf_counter())))

    # Verification search probe
    probe_raw = client.call_tool(
        "knowledgebase_search",
        {
            "query": verify_query,
            "conversation_id": conversation_id,
            "datapack_id": datapack_id,
            "agent_id": agent_id,
            "limit": 5,
        },
    )
    probe_parsed = mc.parse_tool_json(probe_raw)
    probe_hits = _extract_kb_hits(probe_parsed)

    indexed_ok = (
        final_state in TERMINAL_SUCCESS_STATES
        or (already_uploaded and final_state not in TERMINAL_FAILURE_STATES)
        or len(probe_hits) > 0
    )
    overall_ok = bool(s3_post_result["ok"] and final_state not in TERMINAL_FAILURE_STATES and indexed_ok)

    # Strip presigned S3 signature fields from saved receipts for hygiene
    sanitized_init = {
        k: v for k, v in up_parsed.items() if k not in ("url", "fields")
    }
    sanitized_init["had_presigned_url"] = bool(upload_url)
    sanitized_init["presigned_field_count"] = len(fields)

    return {
        "ok": overall_ok,
        "status": "INDEXED" if overall_ok else (
            f"FAILED_{final_state.upper()}" if final_state in TERMINAL_FAILURE_STATES else "PENDING_INDEXING"
        ),
        "playbook_path": str(playbook_path),
        "filename": playbook_path.name,
        "size_bytes": size,
        "content_hash": content_hash,
        "content_head_bytes": len(head_bytes),
        "already_uploaded": already_uploaded,
        "document_key": doc_key or None,
        "s3_reachability_check": s3_check,
        "upload_init": sanitized_init,
        "s3_post": s3_post_result,
        "document_status_polls": status_polls,
        "document_status_final_state": final_state or None,
        "document_status_last": last_status_parsed,
        "verification_search": {
            "query": verify_query,
            "hit_count": len(probe_hits),
            "match_types": sorted({str(h.get("match_type") or "") for h in probe_hits if h.get("match_type")}),
            "document_ids": sorted({str(h.get("document_id") or "") for h in probe_hits if h.get("document_id")}),
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Upload synthetic support playbook to the ContextCon Meko datapack Knowledge Base"
    )
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--datapack-id", default=None)
    parser.add_argument("--datapack-config", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--agent-id", default=mc.SHIFT_FIXTURE["crew_agents"]["intake"])
    parser.add_argument("--playbook", default=str(DEFAULT_PLAYBOOK_PATH))
    parser.add_argument("--poll-interval", type=float, default=5.0)
    parser.add_argument("--poll-timeout", type=float, default=120.0)
    parser.add_argument("--out", default=str(DEFAULT_KB_RECEIPT))
    args = parser.parse_args(argv)

    api_key = mc.load_api_key(Path(args.key_file))
    datapack_id, dp_source = mc.load_datapack_id(args.datapack_id, Path(args.datapack_config))
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-kb-setup")
        conv_id, conv_parsed = client.create_conversation(
            agent_id=args.agent_id,
            datapack_id=datapack_id,
            title="Shared Shift Slice 1(e) - Knowledge Base Playbook Upload",
            metadata={
                "project": mc.SHIFT_FIXTURE["project"],
                "synthetic": True,
                "stage": "slice1e_kb_upload",
            },
        )
        kb_res = ensure_playbook_uploaded(
            client,
            datapack_id=datapack_id,
            conversation_id=conv_id,
            agent_id=args.agent_id,
            playbook_path=Path(args.playbook),
            poll_interval_s=args.poll_interval,
            poll_timeout_s=args.poll_timeout,
        )
        desc_raw = client.call_tool(
            "datapack_describe",
            {
                "datapack_id": datapack_id,
                "include_status": True,
                "conversation_id": conv_id,
            },
        )
        desc_parsed = mc.parse_tool_json(desc_raw)

        receipt = {
            "stage": "slice1e_kb_setup",
            "status": "OK" if kb_res.get("ok") else kb_res.get("status", "FAILED"),
            "synthetic": True,
            "timestamp_utc": mc.utc_now(),
            "pid": os.getpid(),
            "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "datapack_id": datapack_id,
            "datapack_source": dp_source,
            "agent_id": args.agent_id,
            "conversation_id": conv_id,
            "knowledgebase_upload": kb_res,
            "datapack_describe": desc_parsed,
            "initialize_server": init_res.get("serverInfo") if isinstance(init_res, dict) else None,
            "conversation_create": conv_parsed,
            "timings": [t.__dict__ for t in client.timings],
        }
        out_path = Path(args.out)
        mc.save_receipt(out_path, receipt, api_key)
        print(
            f"KB_SETUP_{'OK' if kb_res.get('ok') else 'FAIL'} pid={os.getpid()} "
            f"datapack={datapack_id} filename={Path(args.playbook).name} "
            f"already_uploaded={kb_res.get('already_uploaded')} "
            f"state={kb_res.get('document_status_final_state')} "
            f"probe_hits={kb_res.get('verification_search', {}).get('hit_count', 0)} "
            f"elapsed_ms={receipt['elapsed_total_ms']} out={out_path}",
            flush=True,
        )
        return 0 if kb_res.get("ok") else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
