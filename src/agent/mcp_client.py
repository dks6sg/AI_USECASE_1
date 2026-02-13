"""
MCP Client for Pipeline Debug Agent

Wrapper for calling MCP tools. Supports mock mode for development
and tool registry for LLM prompt generation.
"""

from typing import Optional, Any, Dict, List
import logging
import json

logger = logging.getLogger(__name__)


class MCPClient:
    """
    Client for calling MCP tools.

    Supports:
    - Direct in-process mock calls (for testing/demo)
    - Remote MCP server calls (for production)
    """

    def __init__(
        self,
        server_url: Optional[str] = None,
        use_mock: bool = False,
    ):
        self.server_url = server_url
        self.use_mock = use_mock or (server_url is None)

        if self.use_mock:
            logger.info("MCP Client running in MOCK mode")

    def call_tool(self, tool_name: str, params: Dict[str, Any]) -> Any:
        """Call an MCP tool by name with parameters."""
        logger.info(f"Calling MCP tool: {tool_name} with params: {json.dumps(params, default=str)[:200]}")

        if self.use_mock:
            return self._mock_call(tool_name, params)

        raise NotImplementedError("Remote MCP calls not yet implemented")

    async def call_tool_async(self, tool_name: str, params: Dict[str, Any]) -> Any:
        """Async version of call_tool."""
        return self.call_tool(tool_name, params)

    def _mock_call(self, tool_name: str, params: Dict[str, Any]) -> Any:
        """Return mock data for testing."""
        mock_responses = {
            "get_code_file": {
                "file_path": params.get("file_path", "unknown"),
                "type": "dataflow_m_code",
                "content": "let\n    // M code content...\n    Source = Lakehouse.Contents(null)\nin\n    Source",
                "last_commit": {"id": "abc123", "author": "deepak.singh@company.com", "date": "2026-02-10", "message": "fix: handle null exchange_rate"},
            },
            "get_work_item": {
                "id": params.get("work_item_id", 0),
                "type": "Bug",
                "title": "FactSalesLine row count mismatch with silver_line_items",
                "description": "Gold layer FactSalesLine has 1,247 rows but silver_line_items has 1,302 rows for 2026-02-09. 55 rows missing.",
                "state": "Active",
                "assigned_to": "Deepak Singh",
                "tags": ["data-quality", "gold-layer", "P1"],
                "priority": 1,
            },
            "search_code": [
                {"file_path": "definitions/dataflows/DF_Bronze_To_Silver_Transactions/mashup.pq", "line_number": 42, "match": params.get("search_query", ""), "context": "// match found here"},
            ],
            "get_recent_commits": [
                {"commitId": "abc123", "author": {"name": "Deepak Singh", "date": "2026-02-10"}, "comment": "fix: handle null exchange_rate"},
            ],
            "get_pipeline_runs": [
                {"id": 501, "name": "PL_Bronze_To_Silver_Orchestrator", "result": "succeeded", "createdDate": "2026-02-12T06:00:00Z"},
                {"id": 500, "name": "PL_Bronze_To_Silver_Orchestrator", "result": "failed", "createdDate": "2026-02-11T06:00:00Z", "error": "Column 'exchange_rate' contains null values"},
            ],
            "get_sample_data": {
                "table": params.get("table_name", "unknown"),
                "total_count": 12450,
                "sample_data": [
                    {"invoice_no": "INV-2026-WEB-10005", "transaction_status": "COMPLETED", "store_no": "WEB-STORE-001", "exchange_rate": 1.0, "is_valid_record": True},
                    {"invoice_no": "INV-2026-STR-20032", "transaction_status": None, "store_no": "STR-002", "exchange_rate": None, "is_valid_record": False},
                ],
            },
            "get_data_for_code_context": {
                "identified_tables": ["silver_transactions"],
                "identified_columns": ["invoice_no", "exchange_rate", "transaction_status"],
                "sample_data": {"silver_transactions": [{"invoice_no": "INV-2026-STR-20032", "exchange_rate": None}]},
            },
            "run_validation_query": {
                "validation_type": params.get("validation_type", "null_check"),
                "table": params.get("table_name", "unknown"),
                "column": params.get("column_name"),
                "results": [{"column_name": params.get("column_name", "exchange_rate"), "null_count": 23, "null_pct": 0.18}],
            },
            "compare_layers": {
                "source_table": params.get("source_table", "silver_line_items"),
                "target_table": params.get("target_table", "FactSalesLine"),
                "comparison": [{"source_count": 1302, "target_count": 1247, "count_diff": 55, "source_total": 4520000.00, "target_total": 4385000.00, "amount_diff": 135000.00}],
            },
            "get_quarantine_records": [
                {"quarantine_id": "Q-001", "source_table": "silver_transactions", "invoice_no": "INV-2026-STR-20032", "error_type": "VALIDATION_FAILED", "error_detail": "transaction_status is NULL"},
            ],
            "get_etl_watermark_status": [
                {"table_name": "silver_transactions", "last_processed_timestamp": "2026-02-12T06:45:00", "records_processed": 1250, "status": "SUCCESS"},
            ],
            "parse_dataflow_m_code": {
                "steps": [{"step_name": "Source", "operation": "lakehouse_source"}, {"step_name": "ChangeTypes", "operation": "type_conversion"}],
                "source_tables": ["bronze/retail_transactions"],
                "output_columns": ["invoice_no", "exchange_rate", "gross_amount"],
            },
            "parse_pipeline_json": {
                "name": "PL_Bronze_To_Silver_Orchestrator",
                "activities": [{"name": "DF_Transactions", "type": "ExecuteDataflow", "depends_on": ["Get Last Watermark"]}],
                "dataflow_references": ["DF_Bronze_To_Silver_Transactions", "DF_Bronze_To_Silver_Customers"],
            },
            "analyze_transformation": {
                "code_type": "m_code",
                "potential_issues": ["exchange_rate type conversion may fail on null values"],
                "best_practices": ["Good: null check on invoice_no"],
            },
            "identify_issue_in_code": {
                "likely_issue_location": {"step_name": "ChangeTypes", "operation": "type_conversion"},
                "root_cause_analysis": "Type conversion fails on null exchange_rate values",
                "suggested_fix": "Filter invalid records before type conversion",
                "confidence": 0.85,
            },
            "get_table_schema": {
                "table_name": params.get("table_name", "unknown"),
                "columns": [
                    {"COLUMN_NAME": "invoice_no", "DATA_TYPE": "varchar", "IS_NULLABLE": "NO"},
                    {"COLUMN_NAME": "exchange_rate", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                ],
            },
            "get_lineage": {
                "table": params.get("table_name", "unknown"),
                "upstream": [{"table": "bronze/retail_transactions", "type": "source"}],
                "downstream": [{"table": "gold.FactSalesLine", "type": "fact_load"}],
                "dataflow": "DF_Bronze_To_Silver_Transactions",
            },
        }

        return mock_responses.get(tool_name, {"message": f"No mock data for tool: {tool_name}"})


class MCPToolRegistry:
    """Registry of available MCP tools with schemas for LLM prompts."""

    TOOLS = {
        "get_code_file": {
            "description": "Get a code file from Azure DevOps repository",
            "parameters": {
                "file_path": {"type": "string", "required": True},
                "branch": {"type": "string", "required": False, "default": "main"},
            },
        },
        "get_work_item": {
            "description": "Get Azure DevOps work item (bug, task)",
            "parameters": {
                "work_item_id": {"type": "integer", "required": True},
            },
        },
        "search_code": {
            "description": "Search code in repository",
            "parameters": {
                "search_query": {"type": "string", "required": True},
                "file_filter": {"type": "string", "required": False},
            },
        },
        "get_recent_commits": {
            "description": "Get recent commits for a file or repo",
            "parameters": {
                "file_path": {"type": "string", "required": False},
                "top": {"type": "integer", "required": False, "default": 20},
            },
        },
        "get_pipeline_runs": {
            "description": "Get pipeline run history with status",
            "parameters": {
                "pipeline_name": {"type": "string", "required": False},
                "status": {"type": "string", "required": False},
                "top": {"type": "integer", "required": False, "default": 20},
            },
        },
        "get_sample_data": {
            "description": "Get sample rows from a Fabric table",
            "parameters": {
                "table_name": {"type": "string", "required": True},
                "layer": {"type": "string", "required": False, "default": "silver"},
                "limit": {"type": "integer", "required": False, "default": 10},
            },
        },
        "get_data_for_code_context": {
            "description": "Get sample data based on code snippet",
            "parameters": {
                "code_snippet": {"type": "string", "required": True},
                "context_type": {"type": "string", "required": False, "default": "transformation"},
            },
        },
        "run_validation_query": {
            "description": "Run data validation (null, duplicate, FK checks)",
            "parameters": {
                "validation_type": {"type": "string", "required": True},
                "table_name": {"type": "string", "required": True},
                "column_name": {"type": "string", "required": False},
            },
        },
        "compare_layers": {
            "description": "Compare silver vs gold for reconciliation",
            "parameters": {
                "source_table": {"type": "string", "required": True},
                "target_table": {"type": "string", "required": True},
                "date_filter": {"type": "string", "required": False},
            },
        },
        "get_quarantine_records": {
            "description": "Get failed/rejected records from quarantine",
            "parameters": {
                "table_name": {"type": "string", "required": False},
                "error_type": {"type": "string", "required": False},
                "limit": {"type": "integer", "required": False, "default": 20},
            },
        },
        "get_etl_watermark_status": {
            "description": "Get ETL watermark/checkpoint status",
            "parameters": {
                "table_name": {"type": "string", "required": False},
            },
        },
        "parse_dataflow_m_code": {
            "description": "Parse Power Query M code structure",
            "parameters": {
                "m_code": {"type": "string", "required": True},
            },
        },
        "parse_pipeline_json": {
            "description": "Parse pipeline JSON definition",
            "parameters": {
                "pipeline_json": {"type": "string", "required": True},
            },
        },
        "analyze_transformation": {
            "description": "Analyze code for potential issues",
            "parameters": {
                "code_snippet": {"type": "string", "required": True},
                "code_type": {"type": "string", "required": False, "default": "auto"},
            },
        },
        "identify_issue_in_code": {
            "description": "Given code and error, find issue location",
            "parameters": {
                "code_content": {"type": "string", "required": True},
                "error_message": {"type": "string", "required": True},
            },
        },
        "get_table_schema": {
            "description": "Get table schema (column definitions)",
            "parameters": {
                "table_name": {"type": "string", "required": True},
                "layer": {"type": "string", "required": False, "default": "silver"},
            },
        },
        "get_lineage": {
            "description": "Get data lineage for a table",
            "parameters": {
                "table_name": {"type": "string", "required": True},
                "direction": {"type": "string", "required": False, "default": "both"},
            },
        },
    }

    @classmethod
    def get_all_tools_description(cls) -> str:
        """Get formatted description of all tools for LLM prompts."""
        lines = []
        for name, spec in cls.TOOLS.items():
            params = ", ".join([
                f"{p}" + ("?" if not v.get("required") else "")
                for p, v in spec.get("parameters", {}).items()
            ])
            lines.append(f"- {name}({params}): {spec.get('description', '')}")
        return "\n".join(lines)
