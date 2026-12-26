#!/usr/bin/env python3
"""
Offline loopback integration test suite for ContextCon ("Shared Shift") crew scripts.

Touches ZERO external hosts -- spins up a local mock Meko MCP Streamable HTTP server
on 127.0.0.1 modeling real Meko behaviors (bootstrap conversation_id, datapack scoping,
owner-enforced conversation_get, content-hashed artifact_put/artifact_get, JSON + SSE),
then runs intake.py, worker.py, cold_reader.py, and auditor.py as isolated OS subprocesses.
"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CREW_DIR = Path(__file__).resolve().parent
MOCK_KEY = "mko_tkn_synthetic_offline_crew_test_key_0000"
MOCK_DATAPACK_ID = "11111111-2222-3333-4444-555555555555"
EMPTY_DATAPACK_ID = "99999999-8888-7777-6666-555555555555"


class MockMekoServerState:
    def __init__(self) -> None:
        self.sessions: set[str] = set()
        self.conversations: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.memories: list[dict[str, Any]] = []
        self.promoted_memories: list[dict[str, Any]] = []
        self.artifacts: dict[tuple[str, str], dict[str, Any]] = {}
        self.kb_chunks: list[dict[str, Any]] = [
            {
                "id": "kb-sop-1",
                "document_id": "doc-sop-1",
                "datapack_id": MOCK_DATAPACK_ID,
                "content": "SOP order_cancellation_cutoff CP-200: check dock_scan=FALSE before placing warehouse hold.",
                "match_type": "hybrid",
            }
        ]
        self.sse_mode = False
        self.lock = threading.Lock()


def make_handler(state: MockMekoServerState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def do_POST(self) -> None:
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
                    sid = f"mock-sid-{len(state.sessions) + 1}"
                    state.sessions.add(sid)
                self._send_rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "mock-meko-crew", "version": "0.1.0"},
                        },
                    },
                    session_id=sid,
                )
                return

            if method == "tools/call":
                tname = params.get("name")
                targs = params.get("arguments") or {}
                result_obj = self._handle_tool(tname, targs)
                self._send_rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(result_obj)}],
                            "isError": False,
                        },
                    }
                )
                return

            self.send_response(404)
            self.end_headers()

        def _handle_tool(self, name: str, args: dict[str, Any]) -> Any:
            with state.lock:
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
                    return rec

                conv_id = str(args.get("conversation_id") or "")
                if not conv_id or conv_id not in state.conversations:
                    return {"error": "conversation_id_required"}

                dp_id = str(args.get("datapack_id") or state.conversations[conv_id]["datapack_id"])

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
                    return {"status": "accepted", "message_id": mid, "conversation_id": conv_id}

                if name == "conversation_get":
                    target_cid = str(args.get("conversation_id"))
                    conv = state.conversations[target_cid]
                    req_agent = args.get("agent_id")
                    # Model Meko Quirk #1: strict owner agent_id check on conversation_get
                    if req_agent and req_agent != conv["agent_id"]:
                        return {
                            "error": "agent_id_mismatch",
                            "detail": (
                                f"Conversation {target_cid} belongs to agent '{conv['agent_id']}', "
                                f"not '{req_agent}'."
                            ),
                        }
                    out = dict(conv)
                    if args.get("include_messages"):
                        out["messages"] = list(state.messages[target_cid])
                        out["message_count"] = len(out["messages"])
                    return out

                if name == "memory_add":
                    mid = f"mem-{len(state.memories) + 1:04d}"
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
                    return {"results": [{"id": mid, "memory": row["memory"], "event": "ADD"}]}

                if name == "memory_get_all":
                    src = state.promoted_memories if args.get("promoted") else state.memories
                    rows = [
                        {
                            "id": m["id"],
                            "data": m["memory"],
                            "agent_id": m["agent_id"],
                            "conversation_id": m["run_id"],
                            "is_mine": True,
                        }
                        for m in reversed(src)
                        if m["datapack_id"] == dp_id
                    ]
                    return {"total": len(rows), "memories": rows, "page": 1, "page_size": 100}

                if name == "memory_promote":
                    mids = list(args.get("memory_ids") or [])
                    promoted_now = []
                    remaining = []
                    for m in state.memories:
                        if m["datapack_id"] == dp_id and m["id"] in mids:
                            promoted_now.append(m["id"])
                            state.promoted_memories.append(m)
                            state.kb_chunks.append(
                                {
                                    "id": f"promo-{m['id']}",
                                    "document_id": f"promo-{m['id']}",
                                    "datapack_id": dp_id,
                                    "content": m["memory"],
                                    "match_type": "hybrid",
                                }
                            )
                        else:
                            remaining.append(m)
                    state.memories = remaining
                    return {"status": "promoted", "promoted_ids": promoted_now}

                if name == "knowledgebase_search":
                    q_tokens = [t.lower() for t in str(args.get("query") or "").split() if len(t) > 2]
                    hits = []
                    for c in state.kb_chunks:
                        if c["datapack_id"] != dp_id:
                            continue
                        hay = str(c.get("content") or "").lower()
                        score = sum(1 for tok in q_tokens if tok in hay)
                        if score > 0:
                            item = dict(c)
                            item["score"] = round(score / max(len(q_tokens), 1), 4)
                            hits.append(item)
                    hits.sort(key=lambda r: r["score"], reverse=True)
                    return {"results": hits[: int(args.get("limit") or 10)]}

                if name == "memory_search":
                    q_tokens = [t.lower() for t in str(args.get("query") or "").split() if len(t) > 2]
                    hits = []
                    for m in state.memories:
                        if m["datapack_id"] != dp_id:
                            continue
                        hay = (m["memory"] + " " + json.dumps(m["metadata"])).lower()
                        score = sum(1 for tok in q_tokens if tok in hay)
                        if score > 0:
                            item = dict(m)
                            item["score"] = round(score / max(len(q_tokens), 1), 4)
                            hits.append(item)
                    hits.sort(key=lambda r: r["score"], reverse=True)
                    limit = int(args.get("limit") or 10)
                    return {"results": hits[:limit]}

                if name == "context_search":
                    q_tokens = [t.lower() for t in str(args.get("query") or "").split() if len(t) > 2]
                    hits = []
                    for m in state.memories:
                        if m["datapack_id"] != dp_id:
                            continue
                        hay = (m["memory"] + " " + json.dumps(m["metadata"])).lower()
                        score = sum(1 for tok in q_tokens if tok in hay)
                        if score > 0:
                            item = dict(m)
                            item["score"] = round(score / max(len(q_tokens), 1), 4)
                            hits.append(item)
                    hits.sort(key=lambda r: r["score"], reverse=True)
                    limit = int(args.get("limit") or 10)
                    kb_hits = []
                    for c in state.kb_chunks:
                        if c["datapack_id"] != dp_id:
                            continue
                        hay = str(c.get("content") or "").lower()
                        score = sum(1 for tok in q_tokens if tok in hay)
                        if score > 0:
                            item = dict(c)
                            item["score"] = round(score / max(len(q_tokens), 1), 4)
                            kb_hits.append(item)
                    kb_hits.sort(key=lambda r: r["score"], reverse=True)
                    return {
                        "results": {
                            "knowledge_base": kb_hits[:limit],
                            "memory": hits[:limit],
                            "conversation": {"hits": [], "thread": []},
                        },
                        "match_quality": "high" if (hits or kb_hits) else "low",
                    }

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
                    return {k: v for k, v in rec.items() if k != "content_base64"}

                if name == "artifact_get":
                    chash = str(args.get("content_hash") or "")
                    rec = state.artifacts.get((dp_id, chash))
                    if not rec:
                        return {"error": "artifact_not_found", "content_hash": chash}
                    return rec

                return {"error": f"unknown_tool:{name}"}

        def _send_rpc(self, obj: dict[str, Any], session_id: str | None = None) -> None:
            self.send_response(200)
            if session_id:
                self.send_header("Mcp-Session-Id", session_id)
            if state.sse_mode:
                payload = f"event: message\ndata: {json.dumps(obj)}\n\n".encode("utf-8")
                self.send_header("Content-Type", "text/event-stream")
            else:
                payload = json.dumps(obj).encode("utf-8")
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Handler


class TestSharedShiftCrewOffline(unittest.TestCase):
    def setUp(self) -> None:
        self.state = MockMekoServerState()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_address[1]
        self.endpoint = f"http://127.0.0.1:{self.port}/mcp"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        self.key_file = self.tmp / "mock.key"
        self.key_file.write_text(MOCK_KEY + "\n", encoding="utf-8")
        self.dp_config = self.tmp / "datapack.json"
        self.dp_config.write_text(
            json.dumps({"datapack_id": MOCK_DATAPACK_ID, "datapack_name": "mock-shared-shift"}),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def _run_script(self, script_name: str, extra_args: list[str]) -> subprocess.CompletedProcess[str]:
        cmd = [
            sys.executable,
            str(CREW_DIR / script_name),
            "--endpoint",
            self.endpoint,
            "--key-file",
            str(self.key_file),
            "--datapack-config",
            str(self.dp_config),
            *extra_args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_full_three_beat_shift_and_cf7125_rejection(self) -> None:
        r_intake = self.tmp / "receipt_intake.json"
        r_worker = self.tmp / "receipt_worker.json"
        r_cold = self.tmp / "receipt_cold_reader.json"
        r_audit = self.tmp / "receipt_auditor.json"

        # Beat 1A: Intake (Fang)
        p1 = self._run_script("intake.py", ["--out", str(r_intake)])
        self.assertEqual(p1.returncode, 0, msg=p1.stdout + p1.stderr)
        intake_data = json.loads(r_intake.read_text(encoding="utf-8"))
        self.assertEqual(intake_data["status"], "OK")
        self.assertEqual(intake_data["datapack_id"], MOCK_DATAPACK_ID)
        self.assertEqual(intake_data["agent_id"], "crew:fang-intake")

        # Beat 1B: Worker (Flint) -- verifies intake discovered cold from Meko
        p2 = self._run_script("worker.py", ["--require-intake", "--out", str(r_worker)])
        self.assertEqual(p2.returncode, 0, msg=p2.stdout + p2.stderr)
        worker_data = json.loads(r_worker.read_text(encoding="utf-8"))
        self.assertEqual(worker_data["status"], "OK")
        self.assertTrue(worker_data["intake_evidence"]["found"])
        self.assertEqual(worker_data["confirmation_code"], "CF-6125")

        # Switch to SSE mode for Beat 2 & Beat 3 to verify SSE streamable HTTP parsing too
        self.state.sse_mode = True

        # Beat 2: Cold Reader (Fresh Session) -- zero local receipt args
        p3 = self._run_script("cold_reader.py", ["--out", str(r_cold)])
        self.assertEqual(p3.returncode, 0, msg=p3.stdout + p3.stderr)
        cold_data = json.loads(r_cold.read_text(encoding="utf-8"))
        self.assertEqual(cold_data["status"], "OK")
        self.assertEqual(cold_data["retrieved_confirmation_code"], "CF-6125")
        self.assertTrue(cold_data["worker_artifact_sha256_verified"])

        # Beat 3: Auditor (Bull Shark verification pass) -- rejects fabricated CF-7125 vs real CF-6125
        p4 = self._run_script(
            "auditor.py",
            [
                "--claimed-code",
                "CF-7125",
                "--expect-verdict",
                "REJECTED_FABRICATED_CONFIRMATION_CODE",
                "--out",
                str(r_audit),
            ],
        )
        self.assertEqual(p4.returncode, 0, msg=p4.stdout + p4.stderr)
        audit_data = json.loads(r_audit.read_text(encoding="utf-8"))
        self.assertEqual(audit_data["status"], "OK")
        self.assertEqual(audit_data["verdict"], "REJECTED_FABRICATED_CONFIRMATION_CODE")
        self.assertEqual(audit_data["claimed_confirmation_code"], "CF-7125")
        self.assertEqual(audit_data["stored_confirmation_code"], "CF-6125")
        self.assertTrue(audit_data["verdict_readback_verified"])
        self.assertTrue(audit_data["verdict_doc"]["claim_checks"]["independent_auditor_separation"]["passed"])
        self.assertTrue(audit_data["verdict_doc"]["claim_checks"]["cold_reader_alignment"]["passed"])
        # Confirm worker conversation_get used owner agent_id cleanly (no agent_id_mismatch)
        self.assertNotIn("error", audit_data["worker_conversation_get"])
        self.assertEqual(audit_data["worker_conversation_get"]["message_count"], 1)

        # Positive control: real CF-6125 verifies cleanly and promotes via memory_promote
        r_audit_ok = self.tmp / "receipt_auditor_match.json"
        p5 = self._run_script(
            "auditor.py",
            [
                "--claimed-code",
                "CF-6125",
                "--expect-verdict",
                "VERIFIED_MATCH",
                "--promote-on-approve",
                "--out",
                str(r_audit_ok),
            ],
        )
        self.assertEqual(p5.returncode, 0, msg=p5.stdout + p5.stderr)
        audit_ok_data = json.loads(r_audit_ok.read_text(encoding="utf-8"))
        self.assertTrue(audit_ok_data["verdict_doc"]["learning_gate"]["promoted"])
        self.assertEqual(len(self.state.promoted_memories), 1)
        # Verify knowledgebase_search was invoked by both intake and worker
        self.assertIn("knowledgebase_search", intake_data)
        self.assertIn("knowledgebase_search", worker_data)

        # Self-grading guard: auditor sharing worker's agent_id must fail loudly
        r_audit_self = self.tmp / "receipt_auditor_self.json"
        p6 = self._run_script(
            "auditor.py",
            ["--agent-id", "crew:flint-worker", "--out", str(r_audit_self)],
        )
        self.assertEqual(p6.returncode, 1)
        self.assertEqual(
            json.loads(r_audit_self.read_text(encoding="utf-8"))["verdict"],
            "FAILED_SELF_GRADING_VIOLATION",
        )

        # Empty datapack isolation guard: cold_reader fails loudly with COLD_READ_MISS
        r_cold_miss = self.tmp / "receipt_cold_miss.json"
        p7 = self._run_script(
            "cold_reader.py",
            ["--datapack-id", EMPTY_DATAPACK_ID, "--out", str(r_cold_miss)],
        )
        self.assertEqual(p7.returncode, 1)
        self.assertEqual(
            json.loads(r_cold_miss.read_text(encoding="utf-8"))["status"],
            "COLD_READ_MISS",
        )

        # Zero secret leakage across all outputs and receipts
        for proc in (p1, p2, p3, p4, p5, p6, p7):
            self.assertNotIn(MOCK_KEY, proc.stdout)
            self.assertNotIn(MOCK_KEY, proc.stderr)
        for rf in (r_intake, r_worker, r_cold, r_audit, r_audit_ok, r_audit_self, r_cold_miss):
            txt = rf.read_text(encoding="utf-8")
            self.assertNotIn(MOCK_KEY, txt)
            self.assertNotIn("mko_tkn_", txt)

    def test_static_rails_compliance_on_crew_files(self) -> None:
        forbidden = ["buy.stripe.com", "stripe.com", "mko_tkn_"]
        for py in CREW_DIR.glob("*.py"):
            if py.name == "test_crew_offline.py":
                continue
            txt = py.read_text(encoding="utf-8").lower()
            for bad in forbidden:
                if bad == "mko_tkn_" and py.name == "meko_client.py":
                    # Regex redaction pattern definition only
                    continue
                self.assertNotIn(bad, txt, msg=f"Forbidden string {bad!r} found in {py.name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
