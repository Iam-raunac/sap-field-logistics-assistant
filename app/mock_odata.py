"""Demo server for the subset of OData V4 used by the assistant."""
import re
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .odata import FIELDS, WorkOrder

DEMO_ROOT = "/odata/v4/field-logistics"

# Dates are relative to launch so the overdue example stays reproducible.
SEED = [
    ("WO-1001", "PAT01", "PUMP-07", "Replace transfer pump seal", "OPEN", 1, -6),
    ("WO-1002", "PAT01", "VALVE-12", "Inspect isolation valve", "IN_PROGRESS", 2, -2),
    ("WO-1003", "PAT01", "GEN-03", "Inspect backup generator", "OPEN", 2, 3),
    ("WO-1004", "PAT01", "TANK-01", "Inspect tank level sensor", "CLOSED", 1, -8),
    ("WO-1005", "PAT02", "PUMP-11", "Check transfer pump vibration", "OPEN", 1, -4),
    ("WO-1006", "PAT02", "METER-09", "Calibrate flow meter", "OPEN", 3, 5),
]

STRING_FILTER = re.compile(r"(Status ne|Site eq|OrderId eq) '([A-Z0-9_-]+)'")
DATE_FILTER = re.compile(r"DueDate lt (\d{4}-\d{2}-\d{2})")
PRIORITY_FILTER = re.compile(r"Priority le ([1-3])")
ORDER_BY = "Priority asc,DueDate asc,OrderId asc"


def demo_orders(as_of: date) -> list[WorkOrder]:
    return [
        WorkOrder(
            OrderId=order_id, Site=site, Asset=asset, Description=description,
            Status=status, Priority=priority, DueDate=as_of + timedelta(days=offset),
        )
        for order_id, site, asset, description, status, priority, offset in SEED
    ]


def matches(order: WorkOrder, clause: str) -> bool:
    if match := STRING_FILTER.fullmatch(clause):
        field, op = match[1].split()
        actual = getattr(order, field)
        return actual == match[2] if op == "eq" else actual != match[2]
    if match := DATE_FILTER.fullmatch(clause):
        try:
            return order.DueDate < date.fromisoformat(match[1])
        except ValueError as error:
            raise HTTPException(400, "Invalid DueDate literal.") from error
    if match := PRIORITY_FILTER.fullmatch(clause):
        return order.Priority <= int(match[1])
    raise HTTPException(400, "This demo does not support that filter.")


def create_mock(as_of: date) -> FastAPI:
    app = FastAPI(title="Field Logistics Demo OData")
    orders = demo_orders(as_of)

    @app.get(f"{DEMO_ROOT}/", include_in_schema=False)
    async def service_document():
        return {"@odata.context": "$metadata", "value": [
            {"name": "WorkOrders", "kind": "EntitySet", "url": "WorkOrders"}
        ]}

    @app.get(f"{DEMO_ROOT}/$metadata", include_in_schema=False)
    async def metadata():
        columns = {
            field: "Edm.String" for field in FIELDS.split(",")
        } | {"Priority": "Edm.Int32", "DueDate": "Edm.Date"}
        properties = "".join(
            f'<Property Name="{field}" Type="{kind}" Nullable="false"/>'
            for field, kind in columns.items()
        )
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<edmx:Edmx Version="4.0" xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx">'
            '<edmx:DataServices><Schema Namespace="FieldLogistics" xmlns="http://docs.oasis-open.org/odata/ns/edm">'
            '<EntityType Name="WorkOrder"><Key><PropertyRef Name="OrderId"/></Key>'
            f'{properties}</EntityType><EntityContainer Name="Service">'
            '<EntitySet Name="WorkOrders" EntityType="FieldLogistics.WorkOrder"/>'
            '</EntityContainer></Schema></edmx:DataServices></edmx:Edmx>'
        )
        return Response(xml, media_type="application/xml", headers={"OData-Version": "4.0"})

    @app.get(f"{DEMO_ROOT}/WorkOrders")
    async def work_orders(request: Request):
        params = request.query_params
        fields = set(params.get("$select", FIELDS).split(","))
        if not fields <= set(FIELDS.split(",")) or params.get("$orderby", ORDER_BY) != ORDER_BY:
            raise HTTPException(400, "Unsupported $select or $orderby.")
        top = params.get("$top", "10")
        if not re.fullmatch(r"([1-9]|1[0-9]|20)", top):
            raise HTTPException(400, "$top must be between 1 and 20.")
        clauses = params["$filter"].split(" and ") if "$filter" in params else []
        filtered = [order for order in orders if all(matches(order, clause) for clause in clauses)]
        filtered.sort(key=lambda row: (row.Priority, row.DueDate, row.OrderId))
        return JSONResponse(
            {"@odata.context": "$metadata#WorkOrders", "value": [
                row.model_dump(mode="json", include=fields) for row in filtered[:int(top)]
            ]},
            headers={"OData-Version": "4.0"},
        )

    return app
