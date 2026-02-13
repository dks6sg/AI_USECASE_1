"""
Pipeline Debug Agent

LangGraph-based agent that orchestrates MCP tool calls to debug
Fabric/ADF pipeline issues by combining code analysis, database
queries, and Azure DevOps work items.

4-Node Workflow:
    Understand -> Analyze -> Diagnose -> Synthesize
"""

from typing import TypedDict, Annotated, List, Optional, Any, Dict
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, SystemMessage
import logging
import json

from .prompts import (
    UNDERSTAND_PROMPT,
    ANALYZE_PROMPT,
    DIAGNOSE_PROMPT,
    SYNTHESIZE_PROMPT,
)

logger = logging.getLogger(__name__)


# =============================================================================
# AGENT STATE
# =============================================================================

class PipelineDebugState(TypedDict):
    """State for the Pipeline Debug Agent."""

    # Conversation
    messages: Annotated[List, add_messages]
    user_query: str

    # Code context (optional - from user selection)
    code_selection: Optional[str]
    code_file_path: Optional[str]
    code_type: Optional[str]

    # Work item context (optional)
    work_item_id: Optional[int]
    work_item_details: Optional[Dict]

    # Understanding phase
    debug_type: Optional[str]
    intent_summary: Optional[str]

    # Analysis phase
    query_plan: List[Dict]
    tool_results: List[Dict]
    identified_tables: List[str]
    schema_info: Dict
    data_samples: Dict

    # Diagnosis phase
    root_cause: Optional[str]
    issue_location: Optional[Dict]
    suggested_fix: Optional[str]
    confidence_score: float

    # Output
    final_response: str

    # Control
    error: Optional[str]
    iteration: int
    phase: str


# =============================================================================
# AGENT CLASS
# =============================================================================

class PipelineDebugAgent:
    """
    AI Agent for debugging Fabric/ADF pipelines.

    Uses a 4-node LangGraph workflow:
    1. Understand: Parse intent and identify what to investigate
    2. Analyze: Gather data from AzDO, Fabric, and code analysis
    3. Diagnose: Identify root cause with evidence
    4. Synthesize: Generate actionable response with fix
    """

    def __init__(
        self,
        llm: Any,
        mcp_client: Any,
        max_iterations: int = 5,
    ):
        self.llm = llm
        self.mcp_client = mcp_client
        self.max_iterations = max_iterations
        self.graph = self._build_graph()

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow."""
        workflow = StateGraph(PipelineDebugState)

        workflow.add_node("understand", self._understand_node)
        workflow.add_node("analyze", self._analyze_node)
        workflow.add_node("diagnose", self._diagnose_node)
        workflow.add_node("synthesize", self._synthesize_node)

        workflow.set_entry_point("understand")
        workflow.add_edge("understand", "analyze")
        workflow.add_conditional_edges(
            "analyze",
            self._needs_more_data,
            {
                "more_data": "analyze",
                "diagnose": "diagnose",
                "error": "synthesize",
            },
        )
        workflow.add_edge("diagnose", "synthesize")
        workflow.add_edge("synthesize", END)

        return workflow.compile()

    def _needs_more_data(self, state: PipelineDebugState) -> str:
        """Determine if more data gathering is needed."""
        if state.get("error"):
            return "error"
        if state.get("iteration", 0) >= self.max_iterations:
            return "diagnose"
        plan = state.get("query_plan", [])
        results = state.get("tool_results", [])
        if len(results) < len(plan):
            return "more_data"
        return "diagnose"

    # =========================================================================
    # NODE: UNDERSTAND
    # =========================================================================

    def _understand_node(self, state: PipelineDebugState) -> PipelineDebugState:
        """Phase 1: Understand the user's query and context."""
        logger.info("Phase 1: Understanding query...")

        # Build context message
        context_parts = [f"User Query: {state['user_query']}"]

        if state.get("code_selection"):
            context_parts.append(f"\nSelected Code ({state.get('code_file_path', 'unknown file')}):\n```\n{state['code_selection']}\n```")

        if state.get("work_item_id"):
            context_parts.append(f"\nWork Item ID: {state['work_item_id']}")

        user_content = "\n".join(context_parts)

        try:
            response = self.llm.invoke([
                SystemMessage(content=UNDERSTAND_PROMPT),
                HumanMessage(content=user_content),
            ])

            plan_text = response.content.strip()
            if "```json" in plan_text:
                plan_text = plan_text.split("```json")[1].split("```")[0]
            elif "```" in plan_text:
                plan_text = plan_text.split("```")[1].split("```")[0]

            understanding = json.loads(plan_text)

            state["debug_type"] = understanding.get("debug_type", "unknown")
            state["intent_summary"] = understanding.get("intent_summary", "")
            state["identified_tables"] = understanding.get("tables_to_check", [])
            state["query_plan"] = understanding.get("tool_calls_planned", [])
            state["phase"] = "understand"
            state["iteration"] = state.get("iteration", 0) + 1

        except Exception as e:
            logger.error(f"Understand phase error: {e}")
            # Fallback: create a basic plan based on query content
            state["debug_type"] = "unknown"
            state["query_plan"] = self._fallback_plan(state)
            state["iteration"] = state.get("iteration", 0) + 1

        return state

    # =========================================================================
    # NODE: ANALYZE
    # =========================================================================

    def _analyze_node(self, state: PipelineDebugState) -> PipelineDebugState:
        """Phase 2: Gather data by executing planned tool calls."""
        logger.info("Phase 2: Analyzing (gathering data)...")

        results = state.get("tool_results", [])
        plan = state.get("query_plan", [])

        # Execute planned tool calls
        for tool_call in plan:
            if any(
                r.get("tool") == tool_call.get("tool")
                and r.get("params") == tool_call.get("params")
                for r in results
            ):
                continue  # Skip already-executed calls

            tool_name = tool_call.get("tool")
            params = tool_call.get("params", {})

            try:
                result = self.mcp_client.call_tool(tool_name, params)
                results.append({
                    "tool": tool_name,
                    "params": params,
                    "result": result,
                    "success": True,
                })
            except Exception as e:
                logger.error(f"Tool execution error ({tool_name}): {e}")
                results.append({
                    "tool": tool_name,
                    "params": params,
                    "error": str(e),
                    "success": False,
                })

        state["tool_results"] = results
        state["phase"] = "analyze"

        # Ask LLM if we need more data
        if state.get("iteration", 0) < self.max_iterations:
            try:
                results_summary = json.dumps(results, indent=2, default=str)[:3000]
                response = self.llm.invoke([
                    SystemMessage(content=ANALYZE_PROMPT),
                    HumanMessage(content=(
                        f"User Query: {state['user_query']}\n"
                        f"Debug Type: {state.get('debug_type')}\n"
                        f"Data gathered so far:\n{results_summary}\n\n"
                        f"Do we need more data? Output JSON array of additional tool calls, or [] if enough."
                    )),
                ])

                more_text = response.content.strip()
                if "```json" in more_text:
                    more_text = more_text.split("```json")[1].split("```")[0]
                elif "```" in more_text:
                    more_text = more_text.split("```")[1].split("```")[0]

                additional = json.loads(more_text)
                if additional:
                    state["query_plan"] = plan + additional
                    state["iteration"] = state.get("iteration", 0) + 1

            except Exception:
                pass  # Continue to diagnosis with what we have

        return state

    # =========================================================================
    # NODE: DIAGNOSE
    # =========================================================================

    def _diagnose_node(self, state: PipelineDebugState) -> PipelineDebugState:
        """Phase 3: Root cause analysis using gathered data."""
        logger.info("Phase 3: Diagnosing root cause...")

        results_text = json.dumps(state.get("tool_results", []), indent=2, default=str)

        context_parts = [
            f"User Query: {state['user_query']}",
            f"Debug Type: {state.get('debug_type', 'unknown')}",
        ]

        if state.get("code_selection"):
            context_parts.append(f"Selected Code:\n```\n{state['code_selection']}\n```")

        if state.get("work_item_details"):
            context_parts.append(f"Work Item: {json.dumps(state['work_item_details'], default=str)}")

        context_parts.append(f"Tool Results:\n{results_text}")
        full_context = "\n\n".join(context_parts)

        try:
            response = self.llm.invoke([
                SystemMessage(content=DIAGNOSE_PROMPT),
                HumanMessage(content=full_context),
            ])

            diagnosis_text = response.content.strip()
            if "```json" in diagnosis_text:
                diagnosis_text = diagnosis_text.split("```json")[1].split("```")[0]
            elif "```" in diagnosis_text:
                diagnosis_text = diagnosis_text.split("```")[1].split("```")[0]

            try:
                diagnosis = json.loads(diagnosis_text)
                state["root_cause"] = diagnosis.get("root_cause", "")
                state["issue_location"] = diagnosis.get("issue_location")
                state["suggested_fix"] = json.dumps(diagnosis.get("suggested_fix", {}), indent=2)
                state["confidence_score"] = diagnosis.get("confidence", 0.0)
            except json.JSONDecodeError:
                # LLM returned narrative instead of JSON - use it directly
                state["root_cause"] = diagnosis_text
                state["confidence_score"] = 0.5

        except Exception as e:
            logger.error(f"Diagnosis error: {e}")
            state["root_cause"] = f"Diagnosis failed: {str(e)}"
            state["confidence_score"] = 0.0

        state["phase"] = "diagnose"
        return state

    # =========================================================================
    # NODE: SYNTHESIZE
    # =========================================================================

    def _synthesize_node(self, state: PipelineDebugState) -> PipelineDebugState:
        """Phase 4: Generate user-friendly response."""
        logger.info("Phase 4: Synthesizing response...")

        context_parts = [
            f"User Query: {state['user_query']}",
            f"Debug Type: {state.get('debug_type', 'unknown')}",
            f"Root Cause: {state.get('root_cause', 'Not determined')}",
            f"Issue Location: {json.dumps(state.get('issue_location'), default=str)}",
            f"Suggested Fix: {state.get('suggested_fix', 'None')}",
            f"Confidence: {state.get('confidence_score', 0.0)}",
            f"Tool Results Summary: {json.dumps(state.get('tool_results', [])[:5], indent=2, default=str)}",
        ]

        if state.get("error"):
            context_parts.append(f"Error encountered: {state['error']}")

        try:
            response = self.llm.invoke([
                SystemMessage(content=SYNTHESIZE_PROMPT),
                HumanMessage(content="\n\n".join(context_parts)),
            ])
            state["final_response"] = response.content

        except Exception as e:
            logger.error(f"Synthesis error: {e}")
            state["final_response"] = (
                f"I identified a potential issue but encountered an error generating the full response.\n\n"
                f"**Root Cause:** {state.get('root_cause', 'Unknown')}\n"
                f"**Confidence:** {state.get('confidence_score', 0.0)}\n"
            )

        state["phase"] = "synthesize"
        return state

    # =========================================================================
    # HELPERS
    # =========================================================================

    def _fallback_plan(self, state: PipelineDebugState) -> List[Dict]:
        """Create a fallback investigation plan when LLM parsing fails."""
        plan = []
        query_lower = state.get("user_query", "").lower()

        if state.get("work_item_id"):
            plan.append({"tool": "get_work_item", "params": {"work_item_id": state["work_item_id"]}})

        if state.get("code_selection"):
            plan.append({"tool": "analyze_transformation", "params": {"code_snippet": state["code_selection"]}})

        if "reconcil" in query_lower or "mismatch" in query_lower or "count" in query_lower:
            plan.append({"tool": "compare_layers", "params": {"source_table": "silver_line_items", "target_table": "FactSalesLine"}})
            plan.append({"tool": "get_quarantine_records", "params": {}})

        if "pipeline" in query_lower or "fail" in query_lower:
            plan.append({"tool": "get_pipeline_runs", "params": {"status": "Failed"}})

        if not plan:
            plan.append({"tool": "get_etl_watermark_status", "params": {}})
            plan.append({"tool": "get_sample_data", "params": {"table_name": "silver_transactions", "limit": 5}})

        return plan

    # =========================================================================
    # PUBLIC API
    # =========================================================================

    async def query(
        self,
        user_query: str,
        code_selection: Optional[str] = None,
        code_file_path: Optional[str] = None,
        work_item_id: Optional[int] = None,
    ) -> str:
        """
        Process a debug query and return the response.

        Args:
            user_query: Natural language question
            code_selection: Optional selected code snippet
            code_file_path: Optional file path of the selected code
            work_item_id: Optional Azure DevOps work item ID

        Returns:
            Formatted response with root cause analysis and fix suggestion.
        """
        initial_state = {
            "messages": [],
            "user_query": user_query,
            "code_selection": code_selection,
            "code_file_path": code_file_path,
            "code_type": None,
            "work_item_id": work_item_id,
            "work_item_details": None,
            "debug_type": None,
            "intent_summary": None,
            "query_plan": [],
            "tool_results": [],
            "identified_tables": [],
            "schema_info": {},
            "data_samples": {},
            "root_cause": None,
            "issue_location": None,
            "suggested_fix": None,
            "confidence_score": 0.0,
            "final_response": "",
            "error": None,
            "iteration": 0,
            "phase": "init",
        }

        final_state = await self.graph.ainvoke(initial_state)
        return final_state.get("final_response", "No response generated.")

    def query_sync(
        self,
        user_query: str,
        code_selection: Optional[str] = None,
        code_file_path: Optional[str] = None,
        work_item_id: Optional[int] = None,
    ) -> str:
        """Synchronous version of query."""
        import asyncio
        return asyncio.run(self.query(user_query, code_selection, code_file_path, work_item_id))


# =============================================================================
# FACTORY
# =============================================================================

def create_agent(
    provider: Optional[str] = None,
    mcp_server_url: Optional[str] = None,
) -> PipelineDebugAgent:
    """
    Create a configured PipelineDebugAgent.

    Args:
        provider: LLM provider ("azure_openai" or "anthropic")
        mcp_server_url: MCP server URL (optional)

    Returns:
        Configured PipelineDebugAgent instance.
    """
    import os
    from .mcp_client import MCPClient

    llm_provider = provider or os.getenv("LLM_PROVIDER", "anthropic")

    if llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        api_key = os.getenv("ANTHROPIC_API_KEY")
        model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
        llm = ChatAnthropic(model=model, api_key=api_key, temperature=0, max_tokens=4096)
        logger.info(f"Using Anthropic Claude: {model}")

    else:
        from langchain_openai import AzureChatOpenAI

        llm = AzureChatOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_KEY"),
            deployment_name=os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4"),
            temperature=0,
            max_tokens=4096,
        )
        logger.info(f"Using Azure OpenAI: {os.getenv('AZURE_OPENAI_DEPLOYMENT', 'gpt-4')}")

    mcp_client = MCPClient(server_url=mcp_server_url)
    return PipelineDebugAgent(llm=llm, mcp_client=mcp_client)
