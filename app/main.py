"""FastAPI entry point. Local demo mode is the default."""
import os
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import HumanMessage
from openai import APIError
from pydantic import BaseModel, Field

from .agent import Evidence, build_agent
from .mock_odata import DEMO_ROOT, create_mock
from .odata import ODataError, Priority, ResultLimit, Site, WorkOrder, WorkOrderService, sap_connection


class WorkbenchResult(BaseModel):
    data_source: Literal["mock_odata", "sap_odata"]
    orders: list[WorkOrder]
    additional_page: bool


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=600, pattern=r"\S")


class Answer(BaseModel):
    answer: str
    data_source: Literal["mock_odata", "sap_odata"]
    router: Literal["demo", "llm"]
    evidence: list[Evidence]


def create_app(source=None, routing=None, today=date.today, model=None):
    source = source or os.environ.get("ODATA_MODE", "mock")
    routing = routing or os.environ.get("AGENT_MODE", "demo")
    if source not in ("mock", "sap") or routing not in ("demo", "llm"):
        raise ValueError("ODATA_MODE must be mock or sap, and AGENT_MODE must be demo or llm.")
    demo = create_mock(today()) if source == "mock" else None

    @asynccontextmanager
    async def lifespan(app):
        if demo is not None:
            root = f"http://demo.local{DEMO_ROOT}"
            options = {"transport": httpx.ASGITransport(app=demo)}
        else:
            root, options = sap_connection()
        active_model = None
        if routing == "llm":
            from .models import configured_model
            active_model = model if model is not None else configured_model()
        async with httpx.AsyncClient(timeout=8, follow_redirects=False, **options) as client:
            app.state.work_orders = WorkOrderService(client, root)
            app.state.graph = build_agent(app.state.work_orders, active_model, today)
            yield

    app = FastAPI(title="SAP Field Logistics Assistant", version="2.0.0", lifespan=lifespan)
    data_source = "mock_odata" if source == "mock" else "sap_odata"

    app.mount(
        "/workbench", StaticFiles(directory=Path(__file__).with_name("ui5"), html=True),
        name="workbench",
    )

    @app.get("/api/work-orders", response_model=WorkbenchResult)
    async def work_orders(
        site: Annotated[Site | None, Query()] = None,
        overdue_only: bool = False,
        max_priority: Annotated[Priority | None, Query()] = None,
        limit: Annotated[ResultLimit, Query()] = 20,
    ):
        try:
            result = await app.state.work_orders.list_active(
                site, today() if overdue_only else None, max_priority, limit,
            )
        except ODataError as error:
            raise HTTPException(502, str(error)) from error
        return WorkbenchResult(
            data_source=data_source, orders=result.value, additional_page=bool(result.next_link),
        )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def home():
        return (Path(__file__).with_name("index.html")).read_text(encoding="utf-8")

    @app.post("/chat", response_model=Answer)
    async def chat(body: Question):
        try:
            state = await app.state.graph.ainvoke({"messages": [HumanMessage(content=body.question)]})
        except (APIError, httpx.HTTPError, TimeoutError) as error:
            raise HTTPException(502, "The model provider could not answer the request.") from error
        return Answer(
            answer=state["answer"], evidence=state["evidence"],
            data_source=data_source, router=routing,
        )

    if demo is not None:
        app.mount("", demo)
    return app


app = create_app()
