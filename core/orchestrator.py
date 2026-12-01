import json, operator
from typing import TypedDict, Annotated, Literal, Optional, Any

from langgraph.graph import StateGraph, END
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

from core.config import settings
from core.logger import logger
from core.pydantic_schemas import RoutingDecision


class AgentState(TypedDict):
    messages:       Annotated[list, operator.add]
    current_agent:  str
    user_input:     str
    agent_output:   str
    collaborate:    bool
    next_agent:     Optional[str]
    step1_agent:    Optional[str]
    step1_reply:    Optional[str]
    step2_agent:    Optional[str]
    step2_reply:    Optional[str]
    routing_reason: str
    error:          Optional[str]


_router_llm = ChatGroq(
    api_key=settings.groq_api_key, model=settings.groq_model,
    temperature=0.1, max_tokens=120,
)

ROUTE_PROMPT = """You are an intent classifier for a multi-agent assistant.
Reply ONLY with valid JSON:
{"agent": "<name>", "reason": "<one sentence>", "collaborate": false, "next_agent": null}

If message needs TWO agents, set collaborate=true and next_agent to the second agent.
Agents: "email" | "research" | "calendar" | "travel"
"""


def router_node(state: AgentState) -> AgentState:
    try:
        response = _router_llm.invoke([
            SystemMessage(content=ROUTE_PROMPT),
            HumanMessage(content=state["user_input"]),
        ])
        raw  = response.content.strip().replace("```json","").replace("```","").strip()
        data = json.loads(raw)
        d    = RoutingDecision(**data)
        logger.info(f"Routed to {d.agent} — {d.reason}")
        return {**state, "current_agent": d.agent, "routing_reason": d.reason,
                "collaborate": d.collaborate, "next_agent": d.next_agent}
    except Exception as e:
        logger.warning(f"Routing failed: {e}")
        return {**state, "current_agent": "research",
                "routing_reason": "Routing error — defaulting to research",
                "collaborate": False, "next_agent": None, "error": str(e)}


def _run_agent(agent_class, state: AgentState, label: str) -> AgentState:
    agent = agent_class()
    reply = agent.chat(state["user_input"])
    return {**state, "agent_output": reply, "step1_agent": label, "step1_reply": reply}


def email_node(state):
    from agents.email_agent import EmailAgent
    return _run_agent(EmailAgent, state, "Email Agent")

def research_node(state):
    from agents.research_agent import ResearchAgent
    return _run_agent(ResearchAgent, state, "Research Agent")

def calendar_node(state):
    from agents.calendar_agent import CalendarAgent
    return _run_agent(CalendarAgent, state, "Calendar Agent")

def travel_node(state):
    from agents.travel_agent import TravelAgent
    return _run_agent(TravelAgent, state, "Travel Agent")


def collaboration_node(state: AgentState) -> AgentState:
    if not state.get("collaborate") or not state.get("next_agent"):
        return state
    node_map = {"email": email_node, "research": research_node,
                "calendar": calendar_node, "travel": travel_node}
    second_name = state["next_agent"]
    if second_name not in node_map:
        return state
    handoff = (
        f"Context from {state['step1_agent']}:\n{state['step1_reply']}\n\n"
        f"Original request: {state['user_input']}\n\nTake the appropriate action now."
    )
    temp   = {**state, "user_input": handoff}
    result = node_map[second_name](temp)
    return {**state, "step2_agent": result.get("step1_agent"),
            "step2_reply": result.get("step1_reply"),
            "agent_output": result.get("agent_output", "")}


def route_to_agent(state) -> Literal["email","research","calendar","travel"]:
    return state.get("current_agent", "research")

def should_collaborate(state) -> Literal["collaborate","end"]:
    return "collaborate" if state.get("collaborate") and state.get("next_agent") else "end"


def build_graph():
    g = StateGraph(AgentState)
    for name, fn in [("router", router_node), ("email", email_node),
                     ("research", research_node), ("calendar", calendar_node),
                     ("travel", travel_node), ("collaboration", collaboration_node)]:
        g.add_node(name, fn)
    g.set_entry_point("router")
    g.add_conditional_edges("router", route_to_agent,
                            {"email":"email","research":"research",
                             "calendar":"calendar","travel":"travel"})
    for agent in ["email","research","calendar","travel"]:
        g.add_conditional_edges(agent, should_collaborate,
                                {"collaborate":"collaboration","end":END})
    g.add_edge("collaboration", END)
    return g.compile()


_graph = None

def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
        logger.info("LangGraph compiled")
    return _graph


async def run_graph(user_input: str, session_id: str = "default") -> AgentState:
    graph = get_graph()
    initial: AgentState = {
        "messages": [HumanMessage(content=user_input)],
        "current_agent": "research", "user_input": user_input,
        "agent_output": "", "collaborate": False, "next_agent": None,
        "step1_agent": None, "step1_reply": None,
        "step2_agent": None, "step2_reply": None,
        "routing_reason": "", "error": None,
    }
    config = {"configurable": {"thread_id": session_id}}
    try:
        return await graph.ainvoke(initial, config=config)
    except Exception as e:
        logger.error(f"Graph error: {e}")
        initial["agent_output"] = f"⚠️ System error: {str(e)}"
        initial["error"]        = str(e)
        return initial
