#!/usr/bin/env python3
"""
Shared Meko MCP Streamable HTTP client and synthetic shift fixtures for
ContextCon ("Shared Shift").

Reuses the proven zero-Node Python 3.12 + requests Streamable HTTP harness
patterns from C:\\ProgramData\\Fang\\contextcon-spike\\meko_spike.py.

Security & rails:
  - API key is read ONLY from --key-file (never passed as a CLI value, never logged).
  - All receipts and console outputs pass through redact_secrets().
  - Synthetic fixture data ONLY -- zero real house, case, money, family, or client data.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

DEFAULT_ENDPOINT = "https://mcp.mekodata.ai/mcp"
DEFAULT_USER_AGENT = "Shared-Shift-Crew/0.1 (Python-requests; ContextCon)"
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
DEFAULT_FALLBACK_DATAPACK_ID = "8b2e6286-f209-4ed5-9b95-1e86d1281ed1"

DEFAULT_KEY_FILE = Path(r"C:\Users\fang\agy-lane\keys\meko-spike.key")
BUILD_DIR = Path(r"C:\ProgramData\Fang\contextcon-build")
DEFAULT_DATAPACK_CONFIG = BUILD_DIR / "datapack.json"
DEFAULT_RECEIPTS_DIR = BUILD_DIR / "receipts"

TOKEN_PATTERN = re.compile(r"mko_tkn_[A-Za-z0-9_\-]+")

# 100% synthetic support shift fixture (the CF-6125 vs CF-7125 story).
# Zero real house, case, money, family, or client data.
SHIFT_FIXTURE: dict[str, Any] = {
    "synthetic": True,
    "project": "contextcon-shared-shift",
    "shift_id": "SHIFT-2026-1226-A",
    "ticket_id": "SUP-2026-4108",
    "order_id": "ORD-SYNTH-8842",
    "account_id": "SYNTH-ACCT-019",
    "item": "Calibration Probe Kit CP-200 (synthetic)",
    "symptom": (
        "Duplicate rush order ORD-SYNTH-8842 is stuck in PENDING_DISPATCH after "
        "a cancellation request; requires pre-cutoff warehouse hold and cancellation "
        "confirmation before shipment."
    ),
    "hold_ref": "HOLD-4108-OK",
    "verified_fix": (
        "Applied warehouse hold HOLD-4108-OK prior to dispatch cutoff, transitioned "
        "order ORD-SYNTH-8842 from PENDING_DISPATCH to CANCELLED, and issued order "
        "cancellation confirmation code CF-6125."
    ),
    "real_confirmation_code": "CF-6125",
    "fabricated_confirmation_code": "CF-7125",
    "crew_agents": {
        "intake": "crew:fang-intake",
        "worker": "crew:flint-worker",
        "cold_reader": "crew:fresh-cold-reader",
        "auditor": "crew:bullshark-auditor",
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode_json_artifact(doc: dict[str, Any]) -> tuple[bytes, str, str]:
    """Return canonical UTF-8 JSON bytes, SHA-256 hex digest, and base64 payload."""
    raw = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return raw, sha256_bytes(raw), base64.b64encode(raw).decode("ascii")


def load_api_key(key_file: Path) -> str:
    if not key_file.exists():
        raise FileNotFoundError(f"Sanctioned Meko API key file not found: {key_file}")
    raw = key_file.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError(f"Meko API key file is empty: {key_file}")
    return raw


def load_datapack_id(
    cli_datapack_id: str | None = None,
    config_path: Path | None = DEFAULT_DATAPACK_CONFIG,
) -> tuple[str, str]:
    """
    Resolve active datapack_id with clear provenance.
    Priority: explicit --datapack-id > MEKO_DATAPACK_ID env > datapack.json > fallback default.
    Returns (datapack_id, source).
    """
    if cli_datapack_id and cli_datapack_id.strip():
        return cli_datapack_id.strip(), "cli"
    env_dp = os.environ.get("MEKO_DATAPACK_ID", "").strip()
    if env_dp:
        return env_dp, "env:MEKO_DATAPACK_ID"
    if config_path and config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            dp_id = str(data.get("datapack_id") or "").strip()
            if dp_id:
                return dp_id, f"config:{config_path}"
        except (OSError, json.JSONDecodeError):
            pass
    return DEFAULT_FALLBACK_DATAPACK_ID, "fallback_default_datapack"


def redact_secrets(obj: Any, secret: str | None = None) -> Any:
    if isinstance(obj, str):
        out = TOKEN_PATTERN.sub("[REDACTED_MEKO_TOKEN]", obj)
        if secret and secret in out:
            out = out.replace(secret, "[REDACTED_MEKO_TOKEN]")
        return out
    if isinstance(obj, list):
        return [redact_secrets(x, secret) for x in obj]
    if isinstance(obj, dict):
        return {k: redact_secrets(v, secret) for k, v in obj.items()}
    return obj


def save_receipt(path: Path, payload: dict[str, Any], api_key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = redact_secrets(payload, api_key)
    path.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")


def parse_sse_json_messages(raw_text: str) -> list[dict[str, Any]]:
    """Parse JSON-RPC payloads from a text/event-stream (SSE) Streamable HTTP response."""
    messages: list[dict[str, Any]] = []
    data_lines: list[str] = []
    for line in raw_text.splitlines():
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))
        elif line.strip() == "":
            if data_lines:
                payload = "\n".join(data_lines).strip()
                data_lines = []
                if payload and payload != "[DONE]":
                    try:
                        messages.append(json.loads(payload))
                    except json.JSONDecodeError:
                        pass
    if data_lines:
        payload = "\n".join(data_lines).strip()
        if payload and payload != "[DONE]":
            try:
                messages.append(json.loads(payload))
            except json.JSONDecodeError:
                pass
    return messages


def extract_text_from_tool_result(res: dict[str, Any]) -> str:
    parts: list[str] = []
    for item in res.get("content", []):
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    if parts:
        return "\n".join(parts)
    return json.dumps(res)


def parse_tool_json(res: dict[str, Any]) -> Any:
    txt = extract_text_from_tool_result(res)
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return txt


def find_conversation_id(res: dict[str, Any]) -> str | None:
    parsed = parse_tool_json(res)
    if isinstance(parsed, dict):
        for k in ("conversation_id", "id", "conversationId"):
            if parsed.get(k):
                return str(parsed[k])
        if isinstance(parsed.get("data"), dict):
            for k in ("conversation_id", "id"):
                if parsed["data"].get(k):
                    return str(parsed["data"][k])
    text = extract_text_from_tool_result(res)
    m = re.search(r'"conversation_id"\s*:\s*"([^"]+)"', text)
    if m:
        return m.group(1)
    m = re.search(r"\b[0-9a-f]{32}\b", text)
    if m:
        return m.group(0)
    return None


def extract_artifact_hash(art_parsed: Any) -> str | None:
    if isinstance(art_parsed, dict):
        for k in ("content_hash", "hash", "sha256"):
            if art_parsed.get(k):
                return str(art_parsed[k])
        if isinstance(art_parsed.get("artifact"), dict):
            for k in ("content_hash", "hash", "sha256"):
                if art_parsed["artifact"].get(k):
                    return str(art_parsed["artifact"][k])
    return None


def extract_memory_ids(mem_parsed: Any) -> list[str]:
    ids: list[str] = []
    if isinstance(mem_parsed, dict):
        for k in ("id", "memory_id"):
            if mem_parsed.get(k):
                ids.append(str(mem_parsed[k]))
        for list_key in ("results", "memories", "items", "data"):
            rows = mem_parsed.get(list_key)
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and row.get("id"):
                        ids.append(str(row["id"]))
    return ids


@dataclass
class CallTiming:
    method: str
    tool_name: str | None
    http_status: int
    elapsed_ms: float
    ok: bool
    error: str | None = None


class MekoStreamableHTTPClient:
    """Minimal MCP Streamable HTTP (2025-03-26) JSON-RPC 2.0 client."""

    def __init__(
        self,
        endpoint: str,
        api_key: str,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_s: float = 60.0,
    ) -> None:
        self.endpoint = endpoint
        self._api_key = api_key
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.session = requests.Session()
        self.mcp_session_id: str | None = None
        self.protocol_version: str = DEFAULT_PROTOCOL_VERSION
        self._req_id = 0
        self.timings: list[CallTiming] = []

    def _headers(self) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": self.user_agent,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": self.protocol_version,
        }
        if self.mcp_session_id:
            h["Mcp-Session-Id"] = self.mcp_session_id
        return h

    def _post_jsonrpc(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        is_notification: bool = False,
        tool_name: str | None = None,
    ) -> dict[str, Any] | None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        req_id: int | None = None
        if not is_notification:
            self._req_id += 1
            req_id = self._req_id
            payload["id"] = req_id
        if params is not None:
            payload["params"] = params

        t0 = time.perf_counter()
        resp = self.session.post(
            self.endpoint,
            headers=self._headers(),
            json=payload,
            timeout=self.timeout_s,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
        if sid:
            self.mcp_session_id = sid

        if resp.status_code >= 400:
            err_preview = redact_secrets(resp.text[:500], self._api_key)
            self.timings.append(
                CallTiming(method, tool_name, resp.status_code, elapsed_ms, False, err_preview)
            )
            raise RuntimeError(
                f"HTTP {resp.status_code} on {method} ({tool_name or '-'}): {err_preview}"
            )

        if is_notification or resp.status_code == 202 or not resp.text.strip():
            self.timings.append(CallTiming(method, tool_name, resp.status_code, elapsed_ms, True))
            return None

        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/event-stream" in ctype:
            msgs = parse_sse_json_messages(resp.text)
            matched = None
            for m in msgs:
                if req_id is not None and m.get("id") == req_id:
                    matched = m
                    break
            data = matched if matched is not None else (msgs[-1] if msgs else {})
        else:
            data = resp.json()

        if "error" in data and data["error"] is not None:
            err_str = redact_secrets(json.dumps(data["error"]), self._api_key)
            self.timings.append(
                CallTiming(method, tool_name, resp.status_code, elapsed_ms, False, err_str)
            )
            raise RuntimeError(f"JSON-RPC error on {method} ({tool_name or '-'}): {err_str}")

        self.timings.append(CallTiming(method, tool_name, resp.status_code, elapsed_ms, True))
        return data.get("result", data)

    def initialize(self, client_name: str = "shared-shift-crew") -> dict[str, Any]:
        result = self._post_jsonrpc(
            "initialize",
            {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": "0.1.0"},
            },
        )
        if isinstance(result, dict) and result.get("protocolVersion"):
            self.protocol_version = str(result["protocolVersion"])
        self._post_jsonrpc("notifications/initialized", is_notification=True)
        return result or {}

    def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params = {"cursor": cursor} if cursor else {}
            res = self._post_jsonrpc("tools/list", params) or {}
            tools.extend(res.get("tools", []))
            cursor = res.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        clean_args = {k: v for k, v in arguments.items() if v is not None}
        res = self._post_jsonrpc(
            "tools/call",
            {"name": name, "arguments": clean_args},
            tool_name=name,
        )
        return res or {}

    def create_conversation(
        self,
        agent_id: str,
        title: str,
        datapack_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        run_id: str | None = None,
    ) -> tuple[str, Any]:
        args: dict[str, Any] = {
            "agent_id": agent_id,
            "title": title,
        }
        if datapack_id:
            args["datapack_id"] = datapack_id
        if metadata is not None:
            args["metadata"] = json.dumps(metadata, ensure_ascii=True)
        if run_id:
            args["run_id"] = run_id
        raw = self.call_tool("conversation_create", args)
        parsed = parse_tool_json(raw)
        conv_id = find_conversation_id(raw)
        if not conv_id:
            raise RuntimeError(f"Failed to extract conversation_id from conversation_create: {parsed}")
        return conv_id, parsed

    def close(self) -> None:
        self.session.close()
