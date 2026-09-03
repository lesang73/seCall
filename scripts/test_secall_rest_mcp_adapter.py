import importlib.util
import json
import pathlib
import unittest
from unittest.mock import patch


SCRIPT_PATH = pathlib.Path(__file__).with_name("secall-rest-mcp-adapter.py")
SPEC = importlib.util.spec_from_file_location("secall_rest_mcp_adapter", SCRIPT_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("unable to load adapter module")
ADAPTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ADAPTER)


class AdapterTests(unittest.TestCase):
    def test_tool_definitions_expose_expected_tools(self) -> None:
        names = [tool["name"] for tool in ADAPTER.TOOL_DEFINITIONS]
        self.assertEqual(names, ["recall", "get", "status", "wiki_search", "graph_query"])

    @patch.object(ADAPTER, "_request_json")
    def test_get_maps_mcp_arguments_to_rest(self, request_json) -> None:
        request_json.return_value = {"id": "session-1"}

        result = ADAPTER.call_tool("get", {"id": "session-1", "full": True})

        self.assertEqual(result, {"id": "session-1"})
        request_json.assert_called_once_with(
            "POST", "/api/get", {"session_id": "session-1", "full": True}
        )

    @patch.object(ADAPTER, "_request_json")
    def test_recall_maps_query_type_to_rest_mode(self, request_json) -> None:
        request_json.return_value = {"count": 0, "results": []}

        ADAPTER.call_tool(
            "recall",
            {"queries": [{"type": "semantic", "query": "shared server"}], "limit": 5},
        )

        request_json.assert_called_once_with(
            "POST",
            "/api/recall",
            {"query": "shared server", "mode": "semantic", "limit": 5},
        )

    def test_recall_rejects_multiple_queries_instead_of_dropping_one(self) -> None:
        with self.assertRaisesRegex(ValueError, "exactly one"):
            ADAPTER.call_tool(
                "recall",
                {
                    "queries": [
                        {"type": "keyword", "query": "one"},
                        {"type": "semantic", "query": "two"},
                    ]
                },
            )

    @patch.object(ADAPTER, "call_tool", return_value={"sessions": 1})
    def test_tools_call_wraps_success_in_mcp_content(self, call_tool) -> None:
        response = ADAPTER._handle_message(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "status", "arguments": {}},
            }
        )

        self.assertIsNotNone(response)
        self.assertEqual(response["result"]["content"][0]["type"], "text")
        self.assertEqual(
            json.loads(response["result"]["content"][0]["text"]),
            {"sessions": 1},
        )
        call_tool.assert_called_once_with("status", {})


if __name__ == "__main__":
    unittest.main()
