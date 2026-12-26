#!/usr/bin/env python3
"""
Provision (or resolve existing) dedicated Meko datapack for ContextCon ("Shared Shift").

Bootstrap rule: opens a Meko conversation first so datapack_list / datapack_create /
datapack_describe carry a valid conversation_id.

Outputs:
  - C:\\ProgramData\\Fang\\contextcon-build\\datapack.json (active datapack config)
  - C:\\ProgramData\\Fang\\contextcon-build\\receipt_datapack.json (full MCP receipt)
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

DEFAULT_DATAPACK_NAME = "contextcon-shared-shift-2026"
DEFAULT_DATAPACK_DESC = (
    "Dedicated synthetic support shift datapack for ContextCon Shared Shift "
    "(intake, worker, cold reader, and auditor verification pass). Synthetic data only."
)


PII_FIELDS = {"datapack_owner_name", "datapack_owner_email_id", "owner_email", "email"}


def _strip_owner_pii(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_strip_owner_pii(x) for x in obj]
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED_OWNER_FIELD]" if k in PII_FIELDS else _strip_owner_pii(v))
            for k, v in obj.items()
        }
    return obj


def _datapack_name(dp: dict[str, Any]) -> str:
    return str(dp.get("datapack_name") or dp.get("name") or "").strip()


def _extract_datapack_list(parsed: Any) -> list[dict[str, Any]]:
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        for key in ("datapacks", "results", "items", "data"):
            val = parsed.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _extract_datapack_id(parsed: Any) -> str | None:
    if isinstance(parsed, dict):
        for k in ("datapack_id", "id", "uuid"):
            if parsed.get(k):
                return str(parsed[k])
        for nested in ("datapack", "data", "result"):
            sub = parsed.get(nested)
            if isinstance(sub, dict):
                for k in ("datapack_id", "id", "uuid"):
                    if sub.get(k):
                        return str(sub[k])
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create or resolve the dedicated ContextCon Meko datapack")
    parser.add_argument("--endpoint", default=mc.DEFAULT_ENDPOINT)
    parser.add_argument("--key-file", default=str(mc.DEFAULT_KEY_FILE))
    parser.add_argument("--name", default=DEFAULT_DATAPACK_NAME)
    parser.add_argument("--description", default=DEFAULT_DATAPACK_DESC)
    parser.add_argument("--list-only", action="store_true", help="Only list existing datapacks; do not create")
    parser.add_argument("--config-out", default=str(mc.DEFAULT_DATAPACK_CONFIG))
    parser.add_argument("--receipt-out", default=str(mc.BUILD_DIR / "receipt_datapack.json"))
    args = parser.parse_args(argv)

    api_key = mc.load_api_key(Path(args.key_file))
    client = mc.MekoStreamableHTTPClient(args.endpoint, api_key, timeout_s=60.0)
    agent_id = "crew:flint-setup"
    t0 = time.perf_counter()

    try:
        init_res = client.initialize(client_name="shared-shift-datapack-setup")
        conv_id, conv_parsed = client.create_conversation(
            agent_id=agent_id,
            title="ContextCon Shared Shift - Datapack Provisioning",
            metadata={"project": "contextcon-shared-shift", "synthetic": True, "stage": "slice1a"},
        )

        list_raw = client.call_tool("datapack_list", {"conversation_id": conv_id})
        list_parsed = mc.parse_tool_json(list_raw)
        existing = _extract_datapack_list(list_parsed)

        matched = None
        for dp in existing:
            if _datapack_name(dp) == args.name:
                matched = dp
                break

        created_parsed: Any = None
        action = "list_only"
        datapack_id = _extract_datapack_id(matched) if matched else None

        if not args.list_only:
            if matched and datapack_id:
                action = "reused_existing"
            else:
                create_raw = client.call_tool(
                    "datapack_create",
                    {
                        "name": args.name,
                        "description": args.description,
                        "conversation_id": conv_id,
                    },
                )
                created_parsed = mc.parse_tool_json(create_raw)
                datapack_id = _extract_datapack_id(created_parsed)
                action = "created" if datapack_id else "create_failed"

        describe_parsed: Any = None
        if datapack_id:
            desc_raw = client.call_tool(
                "datapack_describe",
                {
                    "datapack_id": datapack_id,
                    "include_status": True,
                    "conversation_id": conv_id,
                },
            )
            describe_parsed = mc.parse_tool_json(desc_raw)

        receipt = {
            "stage": "slice1a_datapack_setup",
            "timestamp": mc.utc_now(),
            "pid": os.getpid(),
            "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "action": action,
            "requested_name": args.name,
            "datapack_id": datapack_id,
            "bootstrap_conversation_id": conv_id,
            "initialize": init_res,
            "conversation_create": conv_parsed,
            "datapack_list_before": _strip_owner_pii(list_parsed),
            "datapack_create": _strip_owner_pii(created_parsed),
            "datapack_describe": _strip_owner_pii(describe_parsed),
            "timings": [t.__dict__ for t in client.timings],
        }
        mc.save_receipt(Path(args.receipt_out), receipt, api_key)

        if datapack_id and not args.list_only:
            cfg = {
                "project": "contextcon-shared-shift",
                "datapack_name": args.name,
                "datapack_id": datapack_id,
                "action": action,
                "provisioned_at_utc": receipt["timestamp"],
                "endpoint": args.endpoint,
                "synthetic_only": True,
            }
            mc.save_receipt(Path(args.config_out), cfg, api_key)

        summary = {
            "action": action,
            "datapack_name": args.name,
            "datapack_id": datapack_id,
            "existing_count": len(existing),
            "existing_names": [_datapack_name(dp) for dp in existing],
            "elapsed_ms": receipt["elapsed_total_ms"],
            "receipt": args.receipt_out,
        }
        print(json.dumps(mc.redact_secrets(summary, api_key), indent=2))
        return 0 if (args.list_only or datapack_id) else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
