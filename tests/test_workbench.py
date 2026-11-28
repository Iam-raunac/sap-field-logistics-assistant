import os
import unittest
from datetime import date
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from app.mock_odata import DEMO_ROOT
from app.models import configured_model
from app.verify import check_metadata


class TestWorkbench(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(
            create_app("mock", "demo", today=lambda: date(2026, 11, 28))
        ))

    def test_workbench_serves_ui5_code(self):
        html = self.client.get("/workbench/")
        self.assertEqual(html.status_code, 200)
        self.assertIn("sap-ui-bootstrap", html.text)
        javascript = self.client.get("/workbench/workbench.js")
        self.assertEqual(javascript.status_code, 200)
        self.assertIn("sap/m/Table", javascript.text)

    def test_workbench_odata_filters(self):
        response = self.client.get("/api/work-orders", params={
            "site": "PAT01", "overdue_only": True, "max_priority": 1,
        })
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["data_source"], "mock_odata")
        self.assertEqual([order["OrderId"] for order in result["orders"]], ["WO-1001"])

    def test_invalid_workbench_filters(self):
        args = {"site": "PAT01' or '1", "max_priority": 7, "limit": 1001}
        self.assertEqual(self.client.get("/api/work-orders", params=args).status_code, 422)

    def test_workbench_sap_failure_returns_gateway_error(self):
        with patch("app.main.sap_connection", return_value=(
            "https://example.invalid/sap/test",
            {"transport": httpx.MockTransport(lambda req: httpx.Response(403))},
        )):
            with TestClient(create_app("sap", "demo")) as client:
                response = client.get("/api/work-orders")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "OData returned HTTP 403.")

    def test_metadata_verifier_rejects_wrong_date_type(self):
        metadata = self.client.get(DEMO_ROOT + "/$metadata").content
        check_metadata(metadata)
        with self.assertRaisesRegex(ValueError, "DueDate"):
            check_metadata(metadata.replace(b"Edm.Date", b"Edm.String"))

    def test_ollama_uses_local_provider_without_openai_key(self):
        with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}, clear=True):
            model = configured_model()
        self.assertEqual(model.openai_api_base, "http://127.0.0.1:11434/v1")
        self.assertEqual(model.model_name, "qwen3:4b")
        self.assertFalse(model.use_responses_api)

    def test_model_tool_schema_and_result_cross_the_chat_api(self):
        import json
        from langchain_openai import ChatOpenAI

        def model_endpoint(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "qwen3:4b")
            self.assertEqual(
                {tool["function"]["name"] for tool in body["tools"]},
                {"lookup_work_order", "list_active_work_orders"},
            )
            return httpx.Response(200, json={
                "id": "model-test",
                "object": "chat.completion",
                "created": 1,
                "model": "qwen3:4b",
                "choices": [{
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant", "content": None,
                        "tool_calls": [{
                            "id": "call_test", "type": "function",
                            "function": {
                                "name": "list_active_work_orders",
                                "arguments": '{"site":"PAT01","overdue_only":true}',
                            },
                        }],
                    },
                }],
            })

        model = ChatOpenAI(
            model="qwen3:4b", base_url="http://127.0.0.1:11434/v1", api_key="ollama",
            use_responses_api=False, max_retries=0,
            http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(model_endpoint)),
            http_client=httpx.Client(transport=httpx.MockTransport(model_endpoint)),
        )
        with TestClient(create_app("mock", "llm", model=model)) as client:
            result = client.post("/chat", json={"question": "Show overdue work orders at PAT01"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["router"], "llm")
        self.assertEqual(
            [row["OrderId"] for row in result.json()["evidence"][0]["orders"]],
            ["WO-1001", "WO-1002"],
        )
