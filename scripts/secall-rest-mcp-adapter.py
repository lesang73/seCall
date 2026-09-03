#!/opt/homebrew/bin/python3
"""Expose the seCall REST API as a lightweight MCP stdio server."""

from __future__ import annotations

import ipaddress
import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


DEFAULT_REST_BASE_URL = "http://127.0.0.1:28123"
REST_BASE_URL = os.environ.get("SECALL_REST_BASE_URL", DEFAULT_REST_BASE_URL).rstrip("/")
REQUEST_TIMEOUT_SECONDS = float(os.environ.get("SECALL_REST_TIMEOUT", "300"))
PROTOCOL_VERSION = "2025-06-18"


def _validate_base_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "http" or parsed.hostname is None:
        raise ValueError("SECALL_REST_BASE_URL must be an HTTP loopback URL")
    try:
        is_loopback = ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        is_loopback = parsed.hostname == "localhost"
    if not is_loopback or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("SECALL_REST_BASE_URL must target a loopback host without a path")
    return value


_validate_base_url(REST_BASE_URL)


TOOL_DEFINITIONS = [
    {
        "name": "recall",
        "description": (
            "Search agent session history through the shared seCall REST server. "
            "Use one keyword, semantic, or temporal query item per call."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "queries": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["keyword", "semantic", "temporal"],
                            },
                            "query": {"type": "string"},
                        },
                        "required": ["type", "query"],
                    },
                },
                "project": {"type": "string"},
                "agent": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["queries"],
        },
    },
    {
        "name": "get",
        "description": "Retrieve a specific session or turn through the shared seCall REST server.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "full": {"type": "boolean"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "status",
        "description": "Show shared seCall index health and embedding status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "wiki_search",
        "description": "Search seCall wiki knowledge pages through the shared REST server.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "category": {"type": "string", "enum": ["projects", "topics", "decisions"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "mode": {"type": "string", "enum": ["keyword", "semantic", "hybrid"]},
            },
            "required": ["query"],
        },
    },
    {
        "name": "graph_query",
        "description": "Query seCall knowledge graph neighbors through the shared REST server.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "depth": {"type": "integer", "minimum": 1, "maximum": 3},
                "relation": {"type": "string"},
            },
            "required": ["node_id"],
        },
    },
]


def _request_json(method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    request_data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        request_data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(
        f"{REST_BASE_URL}{path}",
        data=request_data,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            body = response.read().decode("utf-8")
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"REST {method} {path} returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"REST {method} {path} unavailable: {error.reason}") from error

    try:
        return json.loads(body)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"REST {method} {path} returned invalid JSON") from error


def _required_string(arguments: dict[str, Any], name: str) -> str:
    value = arguments.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _recall(arguments: dict[str, Any]) -> Any:
    queries = arguments.get("queries")
    if not isinstance(queries, list) or not queries:
        raise ValueError("queries must be a non-empty array")
    if len(queries) != 1:
        raise ValueError("the REST adapter accepts exactly one recall query per call")

    item = queries[0]
    if not isinstance(item, dict):
        raise ValueError("each recall query must be an object")
    query_type = item.get("type")
    if query_type not in {"keyword", "semantic", "temporal"}:
        raise ValueError("recall query type must be keyword, semantic, or temporal")

    payload: dict[str, Any] = {
        "query": _required_string(item, "query"),
        "mode": query_type,
    }
    for key in ("project", "agent", "limit"):
        if arguments.get(key) is not None:
            payload[key] = arguments[key]
    return _request_json("POST", "/api/recall", payload)


def call_tool(name: str, arguments: dict[str, Any] | None) -> Any:
    tool_arguments = arguments if isinstance(arguments, dict) else {}
    if name == "status":
        return _request_json("GET", "/api/status")
    if name == "recall":
        return _recall(tool_arguments)
    if name == "get":
        payload = {"session_id": _required_string(tool_arguments, "id")}
        if tool_arguments.get("full") is not None:
            payload["full"] = tool_arguments["full"]
        return _request_json("POST", "/api/get", payload)
    if name == "wiki_search":
        payload = {"query": _required_string(tool_arguments, "query")}
        for key in ("category", "limit", "mode"):
            if tool_arguments.get(key) is not None:
                payload[key] = tool_arguments[key]
        return _request_json("POST", "/api/wiki", payload)
    if name == "graph_query":
        payload = {"node_id": _required_string(tool_arguments, "node_id")}
        for key in ("depth", "relation"):
            if tool_arguments.get(key) is not None:
                payload[key] = tool_arguments[key]
        return _request_json("POST", "/api/graph", payload)
    raise ValueError(f"unknown tool: {name}")


def _tool_result(value: Any) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(value, ensure_ascii=False, indent=2),
            }
        ]
    }


def _error_result(error: Exception) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": str(error)}], "isError": True}


def _handle_message(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if "id" not in message:
        return None
    if method == "initialize":
        params = message.get("params")
        if not isinstance(params, dict):
            params = {}
        requested_version = params.get("protocolVersion")
        protocol_version = requested_version if isinstance(requested_version, str) else PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "secall-rest-adapter", "version": "0.1.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}}
    if method == "tools/call":
        params = message.get("params")
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            error = {"code": -32602, "message": "tools/call requires a tool name"}
            return {"jsonrpc": "2.0", "id": request_id, "error": error}
        try:
            result = _tool_result(call_tool(params["name"], params.get("arguments")))
        except (RuntimeError, ValueError, TypeError) as error:
            result = _error_result(error)
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    error = {"code": -32601, "message": f"method not found: {method}"}
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("JSON-RPC message must be an object")
            response = _handle_message(message)
        except (json.JSONDecodeError, ValueError) as error:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": str(error)},
            }
        if response is not None:
            print(json.dumps(response, ensure_ascii=False, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
