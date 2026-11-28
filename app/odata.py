"""Read-only OData V4 queries shared by the SAP and demo connectors."""
import os
from datetime import date
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Site = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{2,12}$")]
OrderID = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{3,12}$")]
Priority = Annotated[int, Field(ge=1, le=3)]
ResultLimit = Annotated[int, Field(ge=1, le=20)]
FIELDS = "OrderId,Site,Asset,Description,Status,Priority,DueDate"


class WorkOrder(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    OrderId: OrderID
    Site: Site
    Asset: str
    Description: str
    Status: Literal["OPEN", "IN_PROGRESS", "CLOSED"]
    Priority: Priority
    DueDate: date


class Collection(BaseModel):
    value: list[WorkOrder]
    next_link: str | None = Field(default=None, alias="@odata.nextLink")


class ODataError(RuntimeError):
    """A safe error that can be returned without exposing credentials or URLs."""


class WorkOrderService:
    def __init__(self, client: httpx.AsyncClient, service_root: str):
        self.client = client
        self.service_root = service_root.rstrip("/") + "/"

    async def list_active(
        self,
        site: Site | None = None,
        overdue_before: date | None = None,
        max_priority: Priority | None = None,
        limit: ResultLimit = 10,
    ) -> Collection:
        filters = ["Status ne 'CLOSED'"]
        if site:
            filters.append(f"Site eq '{site}'")
        if overdue_before:
            filters.append(f"DueDate lt {overdue_before.isoformat()}")
        if max_priority is not None:
            filters.append(f"Priority le {max_priority}")
        return await self._query(filters, limit)

    async def lookup(self, order_id: OrderID) -> Collection:
        return await self._query([f"OrderId eq '{order_id}'"], 1)

    async def _query(self, filters: list[str], limit: int) -> Collection:
        params = {
            "$filter": " and ".join(filters),
            "$select": FIELDS,
            "$orderby": "Priority asc,DueDate asc,OrderId asc",
            "$top": limit,
        }
        try:
            response = await self.client.get(self.service_root + "WorkOrders", params=params)
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise ODataError(f"OData returned HTTP {error.response.status_code}.") from error
        except httpx.RequestError as error:
            raise ODataError("Could not reach the OData service.") from error
        try:
            return Collection.model_validate(response.json())
        except ValueError as error:
            raise ODataError("The OData response did not match the WorkOrders contract.") from error


def sap_connection() -> tuple[str, dict]:
    root = os.environ.get("SAP_ODATA_ROOT", "").rstrip("/")
    url = httpx.URL(root)
    if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("SAP_ODATA_ROOT must be an HTTPS service root without credentials or query parameters.")

    user = os.environ.get("SAP_ODATA_USERNAME", "")
    password = os.environ.get("SAP_ODATA_PASSWORD", "")
    token = os.environ.get("SAP_ODATA_BEARER_TOKEN", "")
    headers = {"Accept": "application/json"}
    if token and not (user or password):
        headers["Authorization"] = f"Bearer {token}"
        return root, {"headers": headers}
    if user and password and not token:
        return root, {"auth": (user, password), "headers": headers}
    raise ValueError("Set SAP basic credentials or a bearer token.")
