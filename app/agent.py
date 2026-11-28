"""LangGraph router, typed SAP tools, and deterministic answer rendering."""
import re
from datetime import date
from typing import TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, ConfigDict, ValidationError

from .odata import Collection, ODataError, OrderID, Priority, ResultLimit, Site, WorkOrder


class ActiveOrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site: Site | None = None
    overdue_only: bool = False
    max_priority: Priority | None = None
    limit: ResultLimit = 10


class LookupArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: OrderID


class Evidence(BaseModel):
    tool: str
    criteria: dict
    orders: list[WorkOrder]
    additional_page: bool = False
    error: str | None = None


class AgentState(MessagesState):
    answer: str
    evidence: list[Evidence]


class Plan(TypedDict):
    name: str
    args: dict


def demo_plan(question: str) -> Plan | None:
    """Recognize sample prompts for the key-free demo."""
    upper = question.upper()
    if match := re.search(r"\bWO-[0-9]{3,9}\b", upper):
        return {"name": "lookup_work_order", "args": {"order_id": match[0]}}
    if not re.search(r"\b(orders?|overdue|maintenance|priorities|priority)\b", question, re.I):
        return None
    site = re.search(r"\b(?:PAT\d{2}|(?:AT|SITE) +([A-Z][A-Z0-9]*[0-9]))\b", upper)
    top = re.search(r"\btop\s+(\d+)\b", question, re.I)
    critical = re.search(r"\b(critical|priority[\s-]*1|p1)\b", question, re.I)
    return {"name": "list_active_work_orders", "args": {
        "site": (site[1] or site[0]) if site else None,
        "overdue_only": bool(re.search(r"\b(overdue|late)\b", question, re.I)),
        "max_priority": 1 if critical else None,
        "limit": int(top[1]) if top else 10,
    }}


async def run_query(tool_name, criteria, query):
    try:
        data: Collection = await query
    except ODataError as error:
        evidence = Evidence(tool=tool_name, criteria=criteria, orders=[], error=str(error))
        return str(error), evidence.model_dump(mode="json")
    evidence = Evidence(
        tool=tool_name, criteria=criteria, orders=data.value, additional_page=bool(data.next_link),
    )
    return f"Returned {len(data.value)} work orders.", evidence.model_dump(mode="json")


def build_agent(service, model=None, today=date.today):
    @tool(args_schema=ActiveOrderArgs, response_format="content_and_artifact")
    async def list_active_work_orders(
        site: Site | None = None,
        overdue_only: bool = False,
        max_priority: Priority | None = None,
        limit: ResultLimit = 10,
    ):
        """List active work orders by optional site code, max priority, and result limit. Use overdue_only=true for overdue orders and max_priority=1 for critical orders."""
        cutoff = today() if overdue_only else None
        return await run_query(
            "list_active_work_orders",
            {"site": site, "overdue_before": cutoff.isoformat() if cutoff else None,
             "max_priority": max_priority, "limit": limit},
            service.list_active(site, cutoff, max_priority, limit),
        )

    @tool(args_schema=LookupArgs, response_format="content_and_artifact")
    async def lookup_work_order(order_id: OrderID):
        """Look up one work order by OrderId, including closed orders."""
        return await run_query("lookup_work_order", {"order_id": order_id}, service.lookup(order_id))

    tools = [list_active_work_orders, lookup_work_order]
    schemas = {tool.name: tool.args_schema for tool in tools}
    bound_model = model.bind_tools(tools) if model is not None else None

    async def route(state: AgentState):
        question = state["messages"][0].content
        if bound_model is None:
            plan = demo_plan(question)
            calls = [dict(plan, id="demo-1")] if plan else []
        else:
            routed = await bound_model.ainvoke([
                SystemMessage(content=(
                    "Select read-only tools for SAP Field Logistics work order questions. "
                    "Call tools only if the request can be answered by their documented filters. "
                    "Never fulfill write requests. Use at most three calls. "
                    "For unanswerable requests, make zero calls. Today's date is set by the tools."
                )),
                HumanMessage(content=question),
            ])
            calls = routed.tool_calls

        if len(calls) > 3:
            return {"messages": [AIMessage(content="Ask for up to three work order queries at a time.")]}
        validated = []
        for index, call in enumerate(calls):
            try:
                args = schemas[call["name"]].model_validate(call["args"])
            except (KeyError, ValidationError):
                return {"messages": [AIMessage(content="Use a valid site or order ID and a result limit from 1 to 20.")]}
            validated.append(dict(name=call["name"], args=args.model_dump(), id=f"work-order-{index}"))
        message = "Try asking for overdue orders at PAT01, top 3 critical orders, or work order WO-1001."
        return {"messages": [AIMessage(content="" if validated else message, tool_calls=validated)]}

    def render(state: AgentState):
        evidence = [
            Evidence.model_validate(message.artifact)
            for message in state["messages"] if isinstance(message, ToolMessage)
        ]
        answers = []
        for result in evidence:
            if result.error:
                answers.append(result.error)
                continue
            if not result.orders:
                answers.append("No matching work orders.")
                continue
            lines = [f"Returned {len(result.orders)} work order(s)."]
            lines.extend(
                f"{row.OrderId} | {row.Site} | {row.Asset} | P{row.Priority} | "
                f"{row.Status} | due {row.DueDate.isoformat()} | {row.Description}"
                for row in result.orders
            )
            if result.additional_page:
                lines.append("SAP returned a partial page. Narrow the query for more specific results.")
            answers.append("\n".join(lines))
        answer = "\n\n".join(answers) or str(state["messages"][-1].content)
        return {"answer": answer, "evidence": evidence}

    flow = StateGraph(AgentState)
    flow.add_node("route", route)
    flow.add_node("tools", ToolNode(tools))
    flow.add_node("render", render)
    flow.add_edge(START, "route")
    flow.add_conditional_edges("route", tools_condition, {"tools": "tools", END: "render"})
    flow.add_edge("tools", "render")
    flow.add_edge("render", END)
    return flow.compile()
