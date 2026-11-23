"""agent_graph: bounded LangGraph supervisor workflow (plan -> delegate -> collect -> evaluate -> synthesize).

The task engine (kind `agent.workflow`) owns lifecycle/durability; LangGraph owns only the bounded reasoning state.
"""

MATURITY = "partial"
