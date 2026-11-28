import unittest
from datetime import date
from unittest.mock import patch
from xml.etree import ElementTree

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.main import create_app
from app.mock_odata import DEMO_ROOT

TODAY = date(2026, 11, 28)


def test_date():
    return TODAY


class ModelStub:
    def bind_tools(self, tools):
        assert {tool.name for tool in tools} == {"list_active_work_orders", "lookup_work_order"}
        return self

    async def ainvoke(self, messages):
        assert "PAT02" in messages[-1].content
        return AIMessage(content="", tool_calls=[
            {"name": "list_active_work_orders", "id": "llm-1", "args": {
                "site": "PAT02", "max_priority": 1, "limit": 3,
            }},
            {"name": "lookup_work_order", "id": "llm-2", "args": {"order_id": "WO-1004"}},
        ])


class TestLocalDemo(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app("mock", "demo", today=test_date)))

    def ask(self, question):
        result = self.client.post("/chat", json={"question": question})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_overdue_site_orders(self):
        answer = self.ask("Show overdue work orders at PAT01")
        self.assertEqual((answer["data_source"], answer["router"]), ("mock_odata", "demo"))
        evidence = answer["evidence"][0]
        self.assertEqual(evidence["criteria"]["overdue_before"], TODAY.isoformat())
        self.assertEqual([item["OrderId"] for item in evidence["orders"]], ["WO-1001", "WO-1002"])

    def test_priority_limit(self):
        evidence = self.ask("Show the top 1 critical work order")["evidence"][0]
        self.assertEqual([item["OrderId"] for item in evidence["orders"]], ["WO-1001"])

    def test_lookup_closed_order(self):
        evidence = self.ask("Look up WO-1004")["evidence"][0]
        self.assertEqual(evidence["orders"][0]["Status"], "CLOSED")

    def test_no_match_invalid_limit_and_unrelated_question(self):
        self.assertEqual(self.ask("Look up WO-9999")["answer"], "No matching work orders.")
        self.assertEqual(self.ask("top 50 work orders")["evidence"], [])
        self.assertEqual(self.ask("Write a poem")["evidence"], [])

    def test_odata_metadata_and_query(self):
        result = self.client.get(f"{DEMO_ROOT}/$metadata")
        self.assertEqual(result.status_code, 200)
        root = ElementTree.fromstring(result.text)
        self.assertTrue(any(node.get("Name") == "WorkOrders" for node in root.iter()))
        result = self.client.get(f"{DEMO_ROOT}/WorkOrders", params={"$filter": "DueDate lt bad"})
        self.assertEqual(result.status_code, 400)

    def test_llm_mode_tool_calls_use_same_odata_connector(self):
        with TestClient(create_app("mock", "llm", today=test_date, model=ModelStub())) as client:
            response = client.post("/chat", json={"question": "Find critical PAT02 orders and check WO-1004"})
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["router"], "llm")
        self.assertEqual([group["orders"][0]["OrderId"] for group in payload["evidence"]], ["WO-1005", "WO-1004"])

    def test_sap_mode_sends_expected_request_and_reports_partial_page(self):
        def fake_sap(request):
            self.assertEqual(request.url.path, "/sap/mock/WorkOrders")
            self.assertEqual(request.url.params["$filter"],
                             "Status ne 'CLOSED' and Site eq 'PAT01' and DueDate lt 2026-11-28")
            return httpx.Response(200, json={
                "value": [{
                    "OrderId": "WO-1001", "Site": "PAT01", "Asset": "PUMP-07",
                    "Description": "Replace transfer pump seal", "Status": "OPEN",
                    "Priority": 1, "DueDate": "2026-11-22",
                }],
                "@odata.nextLink": "WorkOrders?$skiptoken=2",
            })

        with patch("app.main.sap_connection", return_value=(
            "https://example.invalid/sap/mock", {"transport": httpx.MockTransport(fake_sap)}
        )):
            with TestClient(create_app("sap", "demo", today=test_date)) as client:
                result = client.post("/chat", json={"question": "Find overdue orders at PAT01"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["data_source"], "sap_odata")
        self.assertTrue(result.json()["evidence"][0]["additional_page"])

    def test_sap_error_is_reported_without_fabricating_orders(self):
        with patch("app.main.sap_connection", return_value=(
            "https://example.invalid/sap/mock",
            {"transport": httpx.MockTransport(lambda req: httpx.Response(403))},
        )):
            with TestClient(create_app("sap", "demo", today=test_date)) as client:
                result = client.post("/chat", json={"question": "Find overdue orders"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["evidence"][0]["orders"], [])
        self.assertIn("HTTP 403", result.json()["answer"])
