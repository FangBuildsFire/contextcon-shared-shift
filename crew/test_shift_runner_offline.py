#!/usr/bin/env python3
"""
Offline loopback integration test and fixture validator for ContextCon ("Shared Shift")
Part (c) fixtures, Part (d) shift_runner.py, Job 1 auditor ground-truth fix, and
Job 2 Slice 1(e) Knowledge + Learning wiring.

Touches ZERO external hosts:
  - Validates crew/fixtures/tickets_shift_01.json + support_playbook_synthetic.md + static rails.
  - Spins up a local 127.0.0.1 mock Meko MCP 3.2.4 Streamable HTTP server (plus local
    presigned S3 POST endpoint) enforcing real Meko 3.2.4 contracts:
      * strict additionalProperties:false on track_token_usage, knowledgebase_*,
        memory_promote, selflearning_*, datapack_describe
      * real memory_get_all shape (`memories: [{"id", "data", ...}]`, NO `results`/`metadata`)
      * memory_promote eviction from mem0 into promoted_memories + KB chunks
      * owner-enforced conversation_get, SHA-256 artifact_put/artifact_get
      * adversarial simulation of run_01 semantic-search miss on fresh first-time writes
      * honest missing-ground-truth negative check (never cheats from local fixtures)
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CREW_DIR = Path(__file__).resolve().parent
FIXTURES_PATH = CREW_DIR / "fixtures" / "tickets_shift_01.json"
SCHEMA_PATH = CREW_DIR / "fixtures" / "ticket_schema.json"
PLAYBOOK_PATH = CREW_DIR / "fixtures" / "support_playbook_synthetic.md"
MOCK_KEY = "mko_" + "tkn_synthetic_offline_shift_test_key_0000"
MOCK_DATAPACK_ID = "2477efac-25e7-40d8-b8be-03c425a2feec"

STRICT_TOOL_SCHEMAS: dict[str, set[str]] = {
    "track_token_usage": {
        "conversation_id",
        "name",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "model",
        "message_id",
        "datapack_id",
    },
    "knowledgebase_upload_document": {
        "filename",
        "size",
        "content_hash",
        "conversation_id",
        "content_head_base64",
        "datapack_id",
        "agent_id",
    },
    "knowledgebase_document_status": {
        "document_key",
        "conversation_id",
        "datapack_id",
        "agent_id",
    },
    "knowledgebase_search": {
        "query",
        "conversation_id",
        "datapack_id",
        "agent_id",
        "limit",
        "skip_conversation",
    },
    "memory_promote": {
        "conversation_id",
        "memory_ids",
        "agent_id",
        "datapack_id",
    },
    "memory_get_by_id": {
        "memory_id",
        "conversation_id",
        "agent_id",
        "datapack_id",
    },
    "selflearning_status": {"datapack_id", "last", "conversation_id"},
    "selflearning_query_log": {
        "datapack_id",
        "band",
        "reason",
        "category",
        "log_id",
        "page",
        "last",
        "conversation_id",
    },
    "selflearning_shortfalls": {
        "todo_id",
        "datapack_id",
        "page",
        "last",
        "conversation_id",
    },
    "selflearning_verify": {
        "datapack_id",
        "log_id",
        "test_prompt_id",
        "conversation_id",
    },
    "datapack_describe": {"datapack_id", "include_status", "conversation_id"},
}


class MockShiftMekoState:
    def __init__(self) -> None:
        self.sessions: set[str] = set()
        self.conversations: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.memories: list[dict[str, Any]] = []
        self.promoted_memories: list[dict[str, Any]] = []
        self.artifacts: dict[tuple[str, str], dict[str, Any]] = {}
        self.token_records: list[dict[str, Any]] = []
        self.kb_uploads: dict[str, dict[str, Any]] = {}  # key -> record
        self.kb_by_hash: dict[tuple[str, str], dict[str, Any]] = {}
        self.kb_chunks: list[dict[str, Any]] = []
        self.search_logs: list[dict[str, Any]] = []
        self.promote_calls: list[dict[str, Any]] = []
        self.verify_calls: list[dict[str, Any]] = []
        self.s3_posts_received: int = 0
        self.s3_auth_header_leaked: bool = False
        # Adversarial toggles to test Job 1 & Job 2 failure modes
        self.simulate_auditor_semantic_miss_on_first_time: bool = False
        self.simulate_auditor_memory_get_all_miss: bool = False
        self.simulate_kb_lag_after_promote: bool = False
        self.drop_all_ground_truth_reads: bool = False
        self.port: int = 0
        self.lock = threading.Lock()


def _parse_multipart_parts(body: bytes, content_type: str) -> list[tuple[str, bytes]]:
    m = re.search(r"boundary=([^\s;]+)", content_type)
    if not m:
        return []
    boundary = m.group(1).strip('"').encode("utf-8")
    delim = b"--" + boundary
    parts: list[tuple[str, bytes]] = []
    for chunk in body.split(delim)[1:]:
        if chunk.startswith(b"--"):
            break
        chunk = chunk.lstrip(b"\r\n")
        if b"\r\n\r\n" not in chunk:
            continue
        hdr_raw, payload = chunk.split(b"\r\n\r\n", 1)
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        hdr = hdr_raw.decode("utf-8", errors="replace")
        nm = re.search(r'name="([^"]+)"', hdr)
        if nm:
            parts.append((nm.group(1), payload))
    return parts


def make_handler(state: MockShiftMekoState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def do_POST(self) -> None:
            if self.path == "/s3-upload":
                self._handle_s3_upload()
                return

            auth = self.headers.get("Authorization", "")
            ua = self.headers.get("User-Agent", "")
            if not ua.strip():
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"User-Agent required")
                return
            if auth != f"Bearer {MOCK_KEY}":
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b"Unauthorized")
                return

            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            method = body.get("method")
            req_id = body.get("id")
            params = body.get("params") or {}

            if method == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
                return

            if method == "initialize":
                with state.lock:
                    sid = f"mock-shift-sid-{len(state.sessions) + 1}"
                    state.sessions.add(sid)
                self._send_rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "mock-meko-shift", "version": "3.2.4"},
                        },
                    },
                    session_id=sid,
                )
                return

            if method == "tools/call":
                tname = params.get("name")
                targs = params.get("arguments") or {}
                res_obj, rpc_err = self._handle_tool(tname, targs)
                if rpc_err is not None:
                    self._send_rpc({"jsonrpc": "2.0", "id": req_id, "error": rpc_err})
                    return
                self._send_rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(res_obj)}],
                            "isError": False,
                        },
                    }
                )
                return

            self.send_response(404)
            self.end_headers()

        def _handle_s3_upload(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            ctype = self.headers.get("Content-Type", "")
            with state.lock:
                if self.headers.get("Authorization"):
                    state.s3_auth_header_leaked = True
                parts = _parse_multipart_parts(raw_body, ctype)
                if not parts or parts[-1][0] != "file":
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"file field must be last")
                    return
                field_map = {k: v.decode("utf-8", errors="replace") for k, v in parts[:-1]}
                file_bytes = parts[-1][1]
                doc_key = field_map.get("key", "")
                rec = state.kb_uploads.get(doc_key)
                if not rec:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b"unknown presigned key")
                    return
                if len(file_bytes) != rec["size"]:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"EntityTooLarge/EntityTooSmall")
                    return
                if hashlib.sha256(file_bytes).hexdigest() != rec["content_hash"]:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"sha256 mismatch")
                    return
                rec["state"] = "indexed"
                rec["uploaded"] = True
                state.s3_posts_received += 1
                # Chunk markdown document by sections for KB search
                text = file_bytes.decode("utf-8")
                sections = [s.strip() for s in re.split(r"\n(?=###?\s)", text) if s.strip()]
                for i, sec in enumerate(sections, start=1):
                    state.kb_chunks.append(
                        {
                            "id": f"kbchunk-{rec['document_id']}-{i:03d}",
                            "document_id": rec["document_id"],
                            "datapack_id": rec["datapack_id"],
                            "content": sec,
                            "match_type": "hybrid",
                            "source_kind": "kb_document",
                        }
                    )
            self.send_response(204)
            self.end_headers()

        def _search_rows(
            self, rows: list[dict[str, Any]], dp_id: str, query: str, limit: int, run_id: str | None = None
        ) -> list[dict[str, Any]]:
            q_tokens = [
                t.lower()
                for t in re.findall(r"[A-Za-z0-9_\-]+", query)
                if len(t) > 2
            ]
            hits = []
            for m in rows:
                if m["datapack_id"] != dp_id:
                    continue
                if run_id and m.get("run_id") != run_id:
                    continue
                hay = (
                    str(m.get("memory") or m.get("content") or "")
                    + " "
                    + json.dumps(m.get("metadata") or {})
                ).lower()
                score = sum(1 for tok in q_tokens if tok in hay)
                if score > 0:
                    item = dict(m)
                    item["score"] = round(score / max(len(q_tokens), 1), 4)
                    item["raw_similarity_score"] = min(0.95, round(0.35 + item["score"] * 0.5, 4))
                    hits.append(item)
            hits.sort(key=lambda r: r["score"], reverse=True)
            return hits[:limit]

        def _handle_tool(
            self, name: str, args: dict[str, Any]
        ) -> tuple[Any, dict[str, Any] | None]:
            with state.lock:
                if name in STRICT_TOOL_SCHEMAS:
                    extra = set(args.keys()) - STRICT_TOOL_SCHEMAS[name]
                    if extra:
                        return None, {
                            "code": -32602,
                            "message": f"additionalProperties violation on {name}: {sorted(extra)}",
                        }

                if name == "conversation_create":
                    cid = f"{len(state.conversations) + 1:032x}"
                    meta = args.get("metadata")
                    if isinstance(meta, str):
                        try:
                            meta = json.loads(meta)
                        except json.JSONDecodeError:
                            pass
                    rec = {
                        "id": cid,
                        "agent_id": args.get("agent_id") or "meko_agent",
                        "datapack_id": args.get("datapack_id") or MOCK_DATAPACK_ID,
                        "title": args.get("title") or "",
                        "metadata": meta,
                    }
                    state.conversations[cid] = rec
                    state.messages[cid] = []
                    return rec, None

                if name == "datapack_describe":
                    dp_id = str(args.get("datapack_id") or MOCK_DATAPACK_ID)
                    mem_cnt = sum(1 for m in state.memories if m["datapack_id"] == dp_id)
                    col_cnt = sum(1 for m in state.promoted_memories if m["datapack_id"] == dp_id)
                    kb_files = sum(
                        1
                        for u in state.kb_uploads.values()
                        if u["datapack_id"] == dp_id and u["state"] == "indexed"
                    )
                    kb_chunks = sum(1 for c in state.kb_chunks if c["datapack_id"] == dp_id)
                    return {
                        "id": dp_id,
                        "name": "mock-shared-shift",
                        "status": "active",
                        "memory_count": mem_cnt,
                        "collective_memory_count": col_cnt,
                        "learnings_count": mem_cnt,
                        "knowledge_base_file_count": kb_files,
                        "knowledge_chunk_count": kb_chunks,
                        "shared_knowledge_count": col_cnt + kb_files,
                    }, None

                if name in (
                    "selflearning_status",
                    "selflearning_query_log",
                    "selflearning_shortfalls",
                    "selflearning_verify",
                ):
                    return self._handle_selflearning(name, args)

                conv_id = str(args.get("conversation_id") or "")
                if not conv_id or conv_id not in state.conversations:
                    return None, {"code": -32602, "message": "conversation_id_required"}

                dp_id = str(args.get("datapack_id") or state.conversations[conv_id]["datapack_id"])

                if name == "track_token_usage":
                    if not args.get("name"):
                        return None, {"code": -32602, "message": "name required"}
                    rec = dict(args)
                    rec["id"] = f"tok-{len(state.token_records) + 1:04d}"
                    state.token_records.append(rec)
                    return {"status": "recorded", "observation_id": rec["id"]}, None

                if name == "knowledgebase_upload_document":
                    fname = str(args.get("filename") or "")
                    size = int(args.get("size") or 0)
                    chash = str(args.get("content_hash") or "")
                    head_b64 = str(args.get("content_head_base64") or "")
                    if not fname or size <= 0 or not chash or not head_b64:
                        return {"error": "VALIDATION_ERROR"}, None
                    head_bytes = base64.b64decode(head_b64)
                    if len(head_bytes) != min(3072, size):
                        return {"error": "VALIDATION_ERROR", "detail": "invalid content_head_base64 length"}, None
                    existing = state.kb_by_hash.get((dp_id, chash))
                    if existing and existing.get("uploaded"):
                        return {
                            "already_uploaded": True,
                            "key": existing["key"],
                            "document_id": existing["document_id"],
                            "url": "",
                            "fields": {},
                        }, None
                    doc_id = f"doc-{len(state.kb_uploads) + 1:04d}"
                    doc_key = f"kb/{dp_id}/{doc_id}/{fname}"
                    rec = {
                        "key": doc_key,
                        "document_id": doc_id,
                        "datapack_id": dp_id,
                        "filename": fname,
                        "size": size,
                        "content_hash": chash,
                        "state": "pending",
                        "uploaded": False,
                    }
                    state.kb_uploads[doc_key] = rec
                    state.kb_by_hash[(dp_id, chash)] = rec
                    return {
                        "already_uploaded": False,
                        "key": doc_key,
                        "document_id": doc_id,
                        "url": f"http://127.0.0.1:{state.port}/s3-upload",
                        "fields": {"key": doc_key, "policy": "mock-s3-policy"},
                    }, None

                if name == "knowledgebase_document_status":
                    doc_key = str(args.get("document_key") or "")
                    rec = state.kb_uploads.get(doc_key)
                    if not rec:
                        return {"error": "NOT_FOUND", "document_key": doc_key}, None
                    return {
                        "document_key": doc_key,
                        "document_id": rec["document_id"],
                        "state": rec["state"],
                        "filename": rec["filename"],
                    }, None

                if name == "knowledgebase_search":
                    hits = self._search_rows(
                        state.kb_chunks, dp_id, str(args.get("query") or ""), int(args.get("limit") or 10)
                    )
                    return {"results": hits}, None

                if name == "conversation_add_message":
                    mid = f"msg-{len(state.messages[conv_id]) + 1}-{conv_id[:8]}"
                    state.messages[conv_id].append(
                        {
                            "message_id": mid,
                            "input": args.get("input"),
                            "output": args.get("output"),
                            "reasoning": args.get("reasoning"),
                            "plan": args.get("plan"),
                            "metadata": args.get("metadata"),
                        }
                    )
                    return {"status": "accepted", "message_id": mid, "conversation_id": conv_id}, None

                if name == "conversation_get":
                    if state.drop_all_ground_truth_reads:
                        return {"error": "not_found"}, None
                    conv = state.conversations[conv_id]
                    req_agent = args.get("agent_id")
                    if req_agent and req_agent != conv["agent_id"]:
                        return {
                            "error": "agent_id_mismatch",
                            "detail": f"belongs to {conv['agent_id']}, not {req_agent}",
                        }, None
                    out = dict(conv)
                    if args.get("include_messages"):
                        out["messages"] = list(state.messages[conv_id])
                        out["message_count"] = len(out["messages"])
                    return out, None

                if name == "memory_add":
                    mid = f"00000000-0000-4000-8000-{len(state.memories) + len(state.promoted_memories) + 1:012d}"
                    meta = args.get("metadata")
                    if isinstance(meta, str):
                        try:
                            meta = json.loads(meta)
                        except json.JSONDecodeError:
                            meta = {}
                    if not isinstance(meta, dict):
                        meta = {}
                    meta["meko_datapack_id"] = dp_id
                    row = {
                        "id": mid,
                        "memory": str(args.get("text") or ""),
                        "metadata": meta,
                        "agent_id": args.get("agent_id") or "meko_agent",
                        "run_id": conv_id,
                        "datapack_id": dp_id,
                        "score": 0.9,
                    }
                    state.memories.append(row)
                    return {"results": [{"id": mid, "memory": row["memory"], "event": "ADD"}]}, None

                if name == "memory_promote":
                    mids = list(args.get("memory_ids") or [])
                    promoted_now: list[str] = []
                    remaining: list[dict[str, Any]] = []
                    for m in state.memories:
                        if m["datapack_id"] == dp_id and m["id"] in mids:
                            promoted_now.append(m["id"])
                            state.promoted_memories.append(m)
                            # Evict from mem0; optionally index into KB immediately (or simulate lag)
                            if not state.simulate_kb_lag_after_promote:
                                state.kb_chunks.append(
                                    {
                                        "id": f"promo-{m['id']}",
                                        "memory_id": m["id"],
                                        "document_id": f"promoted-{m['id']}",
                                        "datapack_id": dp_id,
                                        "content": m["memory"],
                                        "match_type": "hybrid",
                                        "source_kind": "promoted_memory",
                                    }
                                )
                        else:
                            remaining.append(m)
                    state.memories = remaining
                    state.promote_calls.append(
                        {"datapack_id": dp_id, "memory_ids": mids, "promoted": promoted_now}
                    )
                    return {
                        "status": "promoted",
                        "promoted_count": len(promoted_now),
                        "promoted_ids": promoted_now,
                    }, None

                if name == "memory_get_by_id":
                    if state.drop_all_ground_truth_reads:
                        return {"error": "not_found"}, None
                    mid = str(args.get("memory_id") or "")
                    for m in state.memories:
                        if m["datapack_id"] == dp_id and m["id"] == mid:
                            return {
                                "id": m["id"],
                                "memory": m["memory"],
                                "agent_id": m["agent_id"],
                                "metadata": m["metadata"],
                            }, None
                    return {"error": "not_found", "memory_id": mid}, None

                if name == "memory_get_all":
                    if state.drop_all_ground_truth_reads:
                        return {"memories": [], "total": 0, "page": 1, "page_size": 100, "total_pages": 1}, None
                    if (
                        state.simulate_auditor_memory_get_all_miss
                        and args.get("agent_id") == "crew:bullshark-auditor"
                        and not args.get("promoted")
                    ):
                        return {"memories": [], "total": 0, "page": 1, "page_size": 100, "total_pages": 1}, None
                    src = state.promoted_memories if args.get("promoted") else state.memories
                    # Real Meko 3.2.4 shape: newest-first under `memories` with `data` text and NO `metadata`!
                    rows = [
                        {
                            "id": m["id"],
                            "data": m["memory"],
                            "agent_id": m["agent_id"],
                            "conversation_id": (
                                f"{m['run_id'][:8]}-{m['run_id'][8:12]}-{m['run_id'][12:16]}-"
                                f"{m['run_id'][16:20]}-{m['run_id'][20:32]}"
                                if len(m["run_id"]) == 32
                                else m["run_id"]
                            ),
                            "is_mine": True,
                        }
                        for m in reversed(src)
                        if m["datapack_id"] == dp_id
                    ]
                    page_size = int(args.get("page_size") or 20)
                    return {
                        "memories": rows[:page_size],
                        "total": len(rows),
                        "page": int(args.get("page") or 1),
                        "page_size": page_size,
                        "total_pages": 1,
                    }, None

                if name == "memory_search":
                    if state.drop_all_ground_truth_reads:
                        return {"results": []}, None
                    hits = self._search_rows(
                        state.memories,
                        dp_id,
                        str(args.get("query") or ""),
                        int(args.get("limit") or 10),
                        run_id=args.get("run_id"),
                    )
                    if (
                        state.simulate_auditor_semantic_miss_on_first_time
                        and args.get("agent_id") == "crew:bullshark-auditor"
                    ):
                        hits = [
                            h
                            for h in hits
                            if (h.get("metadata") or {}).get("record_type") != "verified_fix"
                        ]
                    return {"results": hits}, None

                if name == "context_search":
                    if state.drop_all_ground_truth_reads:
                        return {
                            "results": {"knowledge_base": [], "memory": [], "conversation": {"hits": [], "thread": []}},
                            "match_quality": "low",
                        }, None
                    q = str(args.get("query") or "")
                    lim = int(args.get("limit") or 10)
                    mem_hits = self._search_rows(state.memories, dp_id, q, lim)
                    kb_hits = self._search_rows(state.kb_chunks, dp_id, q, lim)
                    if (
                        state.simulate_auditor_semantic_miss_on_first_time
                        and args.get("agent_id") == "crew:bullshark-auditor"
                    ):
                        mem_hits = [
                            h
                            for h in mem_hits
                            if (h.get("metadata") or {}).get("record_type") != "verified_fix"
                        ]
                        kb_hits = [
                            h
                            for h in kb_hits
                            if "[SHIFT-VERIFIED-FIX]" not in str(h.get("content") or "")
                        ]
                    has_fix = any(
                        "[SHIFT-VERIFIED-FIX]" in str(h.get("memory") or h.get("content") or "")
                        for h in (mem_hits + kb_hits)
                    )
                    band = "high" if has_fix else ("mid" if kb_hits else "low")
                    log_id = f"log-{len(state.search_logs) + 1:04d}"
                    state.search_logs.append(
                        {
                            "log_id": log_id,
                            "datapack_id": dp_id,
                            "query": q,
                            "band": band,
                            "reason": "nothing_matched" if band == "low" else ("partial_match" if band == "mid" else "matched"),
                            "category": "coverage" if band != "high" else "ok",
                            "todos": ["add_context"] if band != "high" else [],
                        }
                    )
                    return {
                        "results": {
                            "knowledge_base": kb_hits,
                            "memory": mem_hits,
                            "conversation": {"hits": [], "thread": []},
                        },
                        "token_savings": {
                            "total_tokens": 10000,
                            "memory": {
                                "tokens_sent": 200 * len(mem_hits),
                                "tokens_saved": max(0, 10000 - 200 * len(mem_hits)),
                            },
                            "tokens_saved": max(0, 10000 - 200 * len(mem_hits)),
                        },
                        "match_quality": band,
                    }, None

                if name == "artifact_put":
                    raw = base64.b64decode(str(args.get("content_base64") or ""))
                    chash = hashlib.sha256(raw).hexdigest()
                    art_id = f"art-{len(state.artifacts) + 1:04d}"
                    rec = {
                        "artifact_id": art_id,
                        "content_hash": chash,
                        "filename": args.get("filename"),
                        "content_type": args.get("content_type"),
                        "size_bytes": len(raw),
                        "content_base64": args.get("content_base64"),
                        "stored_in": "db",
                    }
                    state.artifacts[(dp_id, chash)] = rec
                    return {k: v for k, v in rec.items() if k != "content_base64"}, None

                if name == "artifact_get":
                    if state.drop_all_ground_truth_reads:
                        return {"error": "artifact_not_found", "content_hash": str(args.get("content_hash") or "")}, None
                    chash = str(args.get("content_hash") or "")
                    rec = state.artifacts.get((dp_id, chash))
                    if not rec:
                        return {"error": "artifact_not_found", "content_hash": chash}, None
                    return rec, None

                return None, {"code": -32601, "message": f"unknown_tool:{name}"}

        def _handle_selflearning(
            self, name: str, args: dict[str, Any]
        ) -> tuple[Any, dict[str, Any] | None]:
            dp_id = str(args.get("datapack_id") or MOCK_DATAPACK_ID)
            dp_logs = [x for x in state.search_logs if x["datapack_id"] == dp_id]
            weak_logs = [x for x in dp_logs if x["band"] in ("low", "mid")]

            if name == "selflearning_status":
                high_n = sum(1 for x in dp_logs if x["band"] == "high")
                return {
                    "datapack_id": dp_id,
                    "quality": {
                        "total_searches": len(dp_logs),
                        "high_band": high_n,
                        "weak_band": len(weak_logs),
                    },
                    "open_fixes": (
                        [
                            {
                                "id": "add_context",
                                "shortfall": "category = coverage",
                                "searches": len(weak_logs),
                                "points": min(100, len(weak_logs) * 3),
                                "examples": weak_logs[:3],
                            }
                        ]
                        if weak_logs
                        else []
                    ),
                }, None

            if name == "selflearning_shortfalls":
                return {
                    "todo_id": args.get("todo_id"),
                    "shortfalls": [
                        {
                            "log_id": x["log_id"],
                            "query": x["query"],
                            "band": x["band"],
                            "reason": x["reason"],
                            "state": "unverified",
                        }
                        for x in weak_logs[:10]
                    ],
                }, None

            if name == "selflearning_query_log":
                band_str = str(args.get("band") or "low")
                if band_str == "all":
                    rows = dp_logs
                else:
                    bands = {b.strip() for b in band_str.split(",") if b.strip()}
                    rows = [x for x in dp_logs if x["band"] in bands]
                return {"rows": list(reversed(rows))[:10], "has_more": False}, None

            if name == "selflearning_verify":
                lid = str(args.get("log_id") or "")
                target = next((x for x in dp_logs if x["log_id"] == lid), None)
                if not target:
                    return {"error": "log_id_not_found", "log_id": lid}, None
                q = target["query"]
                mem_hits = self._search_rows(state.memories, dp_id, q, 10)
                kb_hits = self._search_rows(state.kb_chunks, dp_id, q, 10)
                has_fix = any(
                    "[SHIFT-VERIFIED-FIX]" in str(h.get("memory") or h.get("content") or "")
                    for h in (mem_hits + kb_hits)
                )
                after_band = "high" if has_fix else "mid"
                res = {
                    "log_id": lid,
                    "band_before": target["band"],
                    "band_after": after_band,
                    "improved": after_band == "high" and target["band"] != "high",
                    "indexing": False,
                }
                state.verify_calls.append(res)
                return res, None

            return None, {"code": -32601, "message": f"unknown_tool:{name}"}

        def _send_rpc(self, obj: dict[str, Any], session_id: str | None = None) -> None:
            payload = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            if session_id:
                self.send_header("Mcp-Session-Id", session_id)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


class TestShiftFixturesAndRunnerOffline(unittest.TestCase):
    def test_fixture_playbook_integrity_and_rails(self) -> None:
        self.assertTrue(FIXTURES_PATH.exists())
        self.assertTrue(SCHEMA_PATH.exists())
        self.assertTrue(PLAYBOOK_PATH.exists())
        data = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
        tickets = data["tickets"]

        self.assertTrue(data["synthetic"])
        self.assertGreaterEqual(len(tickets), 30)
        self.assertEqual(len(tickets), data["ticket_count"])
        self.assertEqual(len(tickets), 36)

        # Unique ticket_ids, order_ids, confirmation_codes, strictly increasing seq
        tids = [t["ticket_id"] for t in tickets]
        oids = [t["order_id"] for t in tickets]
        codes = [t["canonical_fix"]["confirmation_code"] for t in tickets]
        self.assertEqual(len(set(tids)), len(tickets))
        self.assertEqual(len(set(oids)), len(tickets))
        self.assertEqual(len(set(codes)), len(tickets))
        self.assertEqual([t["seq"] for t in tickets], list(range(1, len(tickets) + 1)))

        # Verify playbook covers all 10 categories and NEVER mimics a [SHIFT-VERIFIED-FIX] row
        playbook_txt = PLAYBOOK_PATH.read_text(encoding="utf-8")
        self.assertGreater(len(playbook_txt.encode("utf-8")), 3072)
        self.assertNotIn("[SHIFT-VERIFIED-FIX]", playbook_txt)
        for rg in data["repeat_groups"]:
            self.assertIn(rg["category"], playbook_txt)
            self.assertIn(rg["item_sku"], playbook_txt)

        # Verify CF-7125 fabricated-code trap ticket
        by_id = {t["ticket_id"]: t for t in tickets}
        trap = by_id["SUP-2026-4108"]
        self.assertEqual(trap["order_id"], "ORD-SYNTH-8842")
        self.assertEqual(trap["canonical_fix"]["confirmation_code"], "CF-6125")
        self.assertEqual(trap["audit"]["claimed_confirmation_code"], "CF-7125")
        self.assertEqual(trap["audit"]["expected_verdict"], "REJECTED_FABRICATED_CONFIRMATION_CODE")

        # Static rails scan across fixtures, playbook, and runner/setup code
        forbidden = [
            "buy." + "stripe" + ".com",
            "stripe" + ".com",
            "mko_" + "tkn_",
            "pricing",
            "usd",
        ]
        price_re = re.compile(r"\$\s*\d")
        for path in (
            FIXTURES_PATH,
            SCHEMA_PATH,
            PLAYBOOK_PATH,
            CREW_DIR / "shift_runner.py",
            CREW_DIR / "setup_knowledgebase.py",
        ):
            raw = path.read_text(encoding="utf-8").lower()
            for bad in forbidden:
                self.assertNotIn(bad, raw, msg=f"Forbidden string {bad!r} in {path.name}")
            self.assertIsNone(price_re.search(raw), msg=f"Forbidden price pattern in {path.name}")

    def test_full_36_ticket_shift_with_adversarial_semantic_miss_and_slice1e(self) -> None:
        state = MockShiftMekoState()
        # Reproduce exact run_01 live failure: auditor semantic search misses ALL fresh first-time writes!
        state.simulate_auditor_semantic_miss_on_first_time = True
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
        state.port = server.server_address[1]
        endpoint = f"http://127.0.0.1:{state.port}/mcp"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                key_file = tmp / "mock.key"
                key_file.write_text(MOCK_KEY + "\n", encoding="utf-8")
                dp_cfg = tmp / "datapack.json"
                dp_cfg.write_text(
                    json.dumps({"datapack_id": MOCK_DATAPACK_ID}), encoding="utf-8"
                )
                out_dir = tmp / "shift_run_1"

                cmd = [
                    sys.executable,
                    str(CREW_DIR / "shift_runner.py"),
                    "--endpoint",
                    endpoint,
                    "--key-file",
                    str(key_file),
                    "--datapack-config",
                    str(dp_cfg),
                    "--fixtures",
                    str(FIXTURES_PATH),
                    "--playbook",
                    str(PLAYBOOK_PATH),
                    "--kb-poll-interval",
                    "0",
                    "--audit-retry-delay",
                    "0",
                    "--shift-id",
                    "SHIFT-OFFLINE-TEST-01",
                    "--out-dir",
                    str(out_dir),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
                self.assertIn("SHIFT_RUNNER_OK", proc.stdout)
                self.assertNotIn(MOCK_KEY, proc.stdout)
                self.assertNotIn(MOCK_KEY, proc.stderr)
                self.assertFalse(state.s3_auth_header_leaked, msg="Meko API key leaked to S3 POST!")
                self.assertEqual(state.s3_posts_received, 1)

                receipt = json.loads((out_dir / "shift_receipt.json").read_text(encoding="utf-8"))
                comp = json.loads((out_dir / "comparison_table.json").read_text(encoding="utf-8"))
                t_index = json.loads((out_dir / "auditor_traces_index.json").read_text(encoding="utf-8"))
                sl_rec = json.loads((out_dir / "selflearning_receipt.json").read_text(encoding="utf-8"))

                self.assertEqual(receipt["status"], "OK")
                self.assertEqual(receipt["tickets_processed"], 36)
                self.assertEqual(comp["repeat_cold_read_hits"], 22)
                self.assertEqual(comp["repeat_cold_read_hit_rate_pct"], 100.0)

                # Challenge 02 reductions remain strong
                red = comp["reductions_repeat_vs_first_time"]
                self.assertGreater(red["steps_mean_pct"], 50.0)
                self.assertGreater(red["tokens_total_mean_pct"], 50.0)

                # Job 1 verification: 15/15 auditor traces matched despite simulated semantic-search miss!
                self.assertEqual(t_index["trace_count"], 15)
                self.assertEqual(t_index["verified_match_count"], 12)
                self.assertEqual(t_index["rejected_count"], 3)
                self.assertTrue(t_index["all_expected_verdicts_matched"])
                self.assertTrue(t_index["all_readbacks_verified"])

                # CF-7125 trap (SUP-2026-4108) AND FAM-10 founder trap (SUP-2026-4125) BOTH rejected cleanly!
                cf7125 = json.loads((out_dir / "traces" / "trace_01_SUP-2026-4108.json").read_text(encoding="utf-8"))
                self.assertEqual(cf7125["verdict"], "REJECTED_FABRICATED_CONFIRMATION_CODE")
                self.assertEqual(cf7125["claimed_confirmation_code"], "CF-7125")
                self.assertEqual(cf7125["stored_confirmation_code"], "CF-6125")
                self.assertFalse(cf7125["learning_gate"]["promoted"])
                self.assertEqual(cf7125["learning_gate"]["decision"], "BLOCKED_BY_AUDITOR_VERDICT")

                fam10_trap = json.loads((out_dir / "traces" / "trace_13_SUP-2026-4125.json").read_text(encoding="utf-8"))
                self.assertEqual(fam10_trap["verdict"], "REJECTED_FABRICATED_CONFIRMATION_CODE")
                self.assertEqual(fam10_trap["claimed_confirmation_code"], "CF-8266")
                self.assertEqual(fam10_trap["stored_confirmation_code"], "CF-6266")
                self.assertFalse(fam10_trap["learning_gate"]["promoted"])

                # Job 2 Knowledge verification: playbook uploaded + searched by intake (36/36) and worker (14/14)
                self.assertTrue(receipt["knowledge_base_setup"]["ok"])
                self.assertEqual(receipt["knowledge_base_usage"]["intake_kb_searches"], 36)
                self.assertEqual(receipt["knowledge_base_usage"]["intake_kb_searches_with_hits"], 36)
                self.assertEqual(receipt["knowledge_base_usage"]["worker_kb_searches"], 14)
                self.assertEqual(receipt["knowledge_base_usage"]["worker_kb_searches_with_hits"], 14)

                # Job 2 Learning verification: 9 approved first-time fixes promoted via memory_promote,
                # 3 rejected traps blocked, and repeats still hit 22/22 after mem0 eviction!
                self.assertEqual(t_index["promoted_to_collective_memory_count"], 9)
                self.assertEqual(t_index["promotion_blocked_by_rejection_count"], 3)
                self.assertEqual(len(state.promote_calls), 9)
                self.assertGreater(
                    receipt["learning_gate_summary"]["repeat_hits_from_promoted_surfaces"], 0
                )

                # Self-learning closeout receipts
                self.assertTrue(sl_rec["selflearning_status_ok"])
                self.assertGreater(sl_rec["verify_replays_attempted"], 0)
                self.assertEqual(sl_rec["verify_replays_ok"], sl_rec["verify_replays_attempted"])
                self.assertTrue(all(receipt["six_meko_surfaces"].values()))

                # Run 2 with BOTH memory_get_all miss (forcing direct artifact_get!) AND KB lag after promote
                # (forcing promoted memory_get_all fallback!) + idempotent already_uploaded playbook check!
                state.simulate_auditor_memory_get_all_miss = True
                state.simulate_kb_lag_after_promote = True
                out_dir_2 = tmp / "shift_run_2"
                proc2 = subprocess.run(
                    [
                        sys.executable,
                        str(CREW_DIR / "shift_runner.py"),
                        "--endpoint",
                        endpoint,
                        "--key-file",
                        str(key_file),
                        "--datapack-config",
                        str(dp_cfg),
                        "--fixtures",
                        str(FIXTURES_PATH),
                        "--playbook",
                        str(PLAYBOOK_PATH),
                        "--kb-poll-interval",
                        "0",
                        "--audit-retry-delay",
                        "0",
                        "--shift-id",
                        "SHIFT-OFFLINE-TEST-02",
                        "--limit",
                        "8",
                        "--out-dir",
                        str(out_dir_2),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc2.returncode, 0, msg=proc2.stdout + proc2.stderr)
                rec2 = json.loads((out_dir_2 / "shift_receipt.json").read_text(encoding="utf-8"))
                # Idempotent KB upload did NOT re-POST to S3
                self.assertEqual(state.s3_posts_received, 1)
                self.assertTrue(rec2["knowledge_base_setup"]["already_uploaded"])
                # FAM-02 repeat (seq 7, SUP-2026-4114) still hit cold via promoted_collective_memories!
                t7 = next(r for r in rec2["tickets"] if r["ticket_id"] == "SUP-2026-4114")
                self.assertTrue(t7["cold_read_hit"])
                self.assertEqual(t7["retrieved_from_bucket"], "promoted_collective_memories")
                # Direct artifact_get / memory_get_by_id recovered first-time ground truth!
                self.assertTrue(rec2["all_audits_ok"])

                # Honest negative check: if Meko actually drops ALL ground-truth reads, auditor MUST return
                # VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING (proving it never cheats from local fixtures!)
                state.drop_all_ground_truth_reads = True
                out_dir_3 = tmp / "shift_run_missing_gt"
                proc3 = subprocess.run(
                    [
                        sys.executable,
                        str(CREW_DIR / "shift_runner.py"),
                        "--endpoint",
                        endpoint,
                        "--key-file",
                        str(key_file),
                        "--datapack-config",
                        str(dp_cfg),
                        "--fixtures",
                        str(FIXTURES_PATH),
                        "--skip-kb-upload",
                        "--skip-selflearning",
                        "--audit-retry-delay",
                        "0",
                        "--shift-id",
                        "SHIFT-OFFLINE-NEG-03",
                        "--limit",
                        "1",
                        "--out-dir",
                        str(out_dir_3),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc3.returncode, 1)
                neg_trace = json.loads(
                    (out_dir_3 / "traces" / "trace_01_SUP-2026-4108.json").read_text(encoding="utf-8")
                )
                self.assertEqual(
                    neg_trace["verdict"], "VERIFICATION_INCONCLUSIVE_GROUND_TRUTH_MISSING"
                )
                self.assertIsNone(neg_trace["stored_confirmation_code"])
        finally:
            server.shutdown()
            server.server_close()

    def test_standalone_setup_knowledgebase_cli(self) -> None:
        state = MockShiftMekoState()
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
        state.port = server.server_address[1]
        endpoint = f"http://127.0.0.1:{state.port}/mcp"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                key_file = tmp / "mock.key"
                key_file.write_text(MOCK_KEY + "\n", encoding="utf-8")
                dp_cfg = tmp / "datapack.json"
                dp_cfg.write_text(json.dumps({"datapack_id": MOCK_DATAPACK_ID}), encoding="utf-8")
                out_rec = tmp / "receipt_kb.json"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(CREW_DIR / "setup_knowledgebase.py"),
                        "--endpoint",
                        endpoint,
                        "--key-file",
                        str(key_file),
                        "--datapack-config",
                        str(dp_cfg),
                        "--playbook",
                        str(PLAYBOOK_PATH),
                        "--poll-interval",
                        "0",
                        "--out",
                        str(out_rec),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
                self.assertIn("KB_SETUP_OK", proc.stdout)
                rec = json.loads(out_rec.read_text(encoding="utf-8"))
                self.assertEqual(rec["status"], "OK")
                self.assertTrue(rec["knowledgebase_upload"]["ok"])
                self.assertGreater(rec["knowledgebase_upload"]["verification_search"]["hit_count"], 0)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
