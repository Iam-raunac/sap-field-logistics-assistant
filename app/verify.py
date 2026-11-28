"""Check the SAP OData contract and optionally the running assistant."""
import argparse
import asyncio
from datetime import date
from xml.etree import ElementTree

import httpx

from .odata import FIELDS, ODataError, WorkOrderService, sap_connection

EDM_NS = {"edm": "http://docs.oasis-open.org/odata/ns/edm"}
EXPECTED_IDS = ["WO-1001", "WO-1002"]


def check_metadata(content: bytes):
    document = ElementTree.fromstring(content)
    entity_set = document.find(".//edm:EntitySet[@Name='WorkOrders']", EDM_NS)
    if entity_set is None:
        raise ValueError("WorkOrders entity set is missing from $metadata.")
    entity_name = entity_set.get("EntityType", "").rsplit(".", 1)[-1]
    entity = document.find(f".//edm:EntityType[@Name='{entity_name}']", EDM_NS)
    if entity is None:
        raise ValueError("WorkOrders entity type is missing from $metadata.")

    properties = {p.get("Name"): p.get("Type") for p in entity.findall("edm:Property", EDM_NS)}
    expected = dict.fromkeys(FIELDS.split(","), "Edm.String")
    expected.update(Priority="Edm.Int32", DueDate="Edm.Date")
    for field, expected_type in expected.items():
        if properties.get(field) != expected_type:
            raise ValueError(f"Expected {field} to be {expected_type} in $metadata.")


async def verify(app_url: str | None, require_llm: bool):
    root, options = sap_connection()
    async with httpx.AsyncClient(follow_redirects=False, timeout=12, **options) as client:
        metadata = await client.get(root + "/$metadata", headers={"Accept": "application/xml"})
        if metadata.status_code != 200:
            raise ValueError(f"SAP $metadata returned HTTP {metadata.status_code}.")
        check_metadata(metadata.content)
        print("PASS: SAP $metadata includes the WorkOrders contract.")

        orders = await WorkOrderService(client, root).list_active(site="PAT01", overdue_before=date.today())
        if [order.OrderId for order in orders.value] != EXPECTED_IDS:
            raise ValueError("PAT01 query returned unexpected IDs. Refresh and verify the six demo records.")
        print("PASS: SAP OData returned overdue orders WO-1001 and WO-1002.")

    if app_url:
        async with httpx.AsyncClient(follow_redirects=False, timeout=200) as client:
            result = await client.post(
                app_url.rstrip("/") + "/chat",
                json={"question": "Show overdue work orders at PAT01"},
            )
        if result.status_code != 200:
            raise ValueError(f"Assistant returned HTTP {result.status_code}.")
        payload = result.json()
        if payload.get("data_source") != "sap_odata":
            raise ValueError("Assistant is not configured for live SAP OData.")
        if require_llm and payload.get("router") != "llm":
            raise ValueError("Assistant is not configured for LLM routing.")
        evidence = payload.get("evidence", [])
        if not any([row.get("OrderId") for row in item.get("orders", [])] == EXPECTED_IDS for item in evidence):
            raise ValueError("Assistant did not return the two expected PAT01 orders.")
        print(f"PASS: Assistant returned matching SAP work orders using {payload.get('router')} routing.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-url", help="Optional running assistant URL, e.g. http://127.0.0.1:8000")
    parser.add_argument("--require-llm", action="store_true", help="Require the assistant to use LLM routing.")
    args = parser.parse_args()
    if args.require_llm and not args.app_url:
        parser.error("--require-llm requires --app-url")
    try:
        asyncio.run(verify(args.app_url, args.require_llm))
    except (ValueError, ODataError, ElementTree.ParseError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    except httpx.RequestError:
        parser.exit(1, "FAIL: Could not connect to SAP or the running assistant.\n")


if __name__ == "__main__":
    main()
