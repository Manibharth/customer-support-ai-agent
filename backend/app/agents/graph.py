"""LangGraph state machine for the multi-agent support workflow.

    START → guard → memory → classify → supervisor ─┬─ faq ───────┐
                                         ▲          ├─ order ─────┤
                                         │          ├─ billing ───┤
                                         │          ├─ refund ────┤
                                         └─handoff──┼─ technical ─┤→ generate → validate → END
                                                    ├─ ticket ────┤
                                                    ├─ escalation ┤
                                                    └─ general ───┘
"""
from __future__ import annotations

from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.agents import nodes
from app.agents.state import SupportState

SPECIALISTS = {
    "faq": nodes.faq_agent,
    "order": nodes.order_agent,
    "billing": nodes.billing_agent,
    "refund": nodes.refund_agent,
    "technical": nodes.technical_agent,
    "ticket": nodes.ticket_agent,
    "escalation": nodes.escalation_agent,
    "general": nodes.general_agent,
}


@lru_cache
def build_graph():
    g = StateGraph(SupportState)
    g.add_node("guard", nodes.guard_node)
    g.add_node("memory", nodes.memory_node)
    g.add_node("classify", nodes.classify_node)
    g.add_node("supervisor", nodes.supervisor_node)
    for name, fn in SPECIALISTS.items():
        g.add_node(name, fn)
    g.add_node("generate", nodes.generate_node)
    g.add_node("validate", nodes.validate_node)

    g.add_edge(START, "guard")
    g.add_edge("guard", "memory")
    g.add_edge("memory", "classify")
    g.add_edge("classify", "supervisor")
    g.add_conditional_edges("supervisor", nodes.route_from_supervisor,
                            {**{n: n for n in SPECIALISTS}, "generate": "generate"})
    for name in SPECIALISTS:
        g.add_conditional_edges(name, nodes.route_after_agent, {"supervisor": "supervisor", "generate": "generate"})
    g.add_edge("generate", "validate")
    g.add_edge("validate", END)
    return g.compile()
