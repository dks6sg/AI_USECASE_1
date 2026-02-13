"""
Pipeline Debug MCP Server

Main entry point for the MCP server that exposes Azure DevOps,
Fabric database, code analysis, and schema tools.

Usage:
    mcp dev src/mcp_server/server.py
    python -m src.mcp_server.server
"""

from mcp.server.fastmcp import FastMCP
from typing import Optional, List, Dict, Any
import logging

from .tools import azdo_tools, fabric_tools, code_tools, schema_tools
from .clients.azdo_client import AzureDevOpsClient
from .clients.fabric_client import FabricDebugClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize MCP server
mcp = FastMCP(
    "Pipeline Debug Agent",
    description="MCP server for debugging Fabric/ADF pipelines using Azure DevOps, database, and code analysis"
)

# Lazy-loaded clients
_azdo_client: Optional[AzureDevOpsClient] = None
_fabric_client: Optional[FabricDebugClient] = None


def get_azdo_client() -> AzureDevOpsClient:
    global _azdo_client
    if _azdo_client is None:
        import os
        _azdo_client = AzureDevOpsClient(
            organization=os.getenv("AZDO_ORGANIZATION", ""),
            project=os.getenv("AZDO_PROJECT", ""),
            repository=os.getenv("AZDO_REPOSITORY", "fabric-adf-gen2-project"),
            pat=os.getenv("AZDO_PAT", ""),
            mock_mode=os.getenv("DEBUG_MOCK_MODE", "true").lower() == "true",
        )
    return _azdo_client


def get_fabric_client() -> FabricDebugClient:
    global _fabric_client
    if _fabric_client is None:
        _fabric_client = FabricDebugClient()
    return _fabric_client


# =============================================================================
# AZURE DEVOPS TOOLS
# =============================================================================

@mcp.tool()
async def get_code_file(
    file_path: str,
    branch: str = "main",
) -> dict:
    """
    Get a code file from the Azure DevOps repository.

    Args:
        file_path: Path to file in repo (e.g., "definitions/dataflows/.../mashup.pq")
        branch: Branch name (default: main)

    Returns:
        File content with metadata including type, last commit info.
    """
    client = get_azdo_client()
    return await azdo_tools.get_code_file(client, file_path, branch)


@mcp.tool()
async def get_work_item(work_item_id: int) -> dict:
    """
    Get an Azure DevOps work item (bug, task, user story).

    Args:
        work_item_id: Work item ID number

    Returns:
        Work item with type, title, description, state, assignee, tags.
    """
    client = get_azdo_client()
    return await azdo_tools.get_work_item(client, work_item_id)


@mcp.tool()
async def search_code(
    search_query: str,
    file_filter: Optional[str] = None,
) -> list:
    """
    Search code in the Azure DevOps repository.

    Args:
        search_query: Text or pattern to search for
        file_filter: Optional file extension filter (e.g., "*.pq")

    Returns:
        List of matches with file_path, line_number, and context.
    """
    client = get_azdo_client()
    return await azdo_tools.search_code(client, search_query, file_filter)


@mcp.tool()
async def get_recent_commits(
    file_path: Optional[str] = None,
    top: int = 20,
) -> list:
    """
    Get recent commits, optionally filtered by file path.

    Args:
        file_path: Optional file to filter commits by
        top: Max commits to return (default 20)

    Returns:
        List of commits with author, date, message, and change counts.
    """
    client = get_azdo_client()
    return await azdo_tools.get_recent_commits(client, file_path, top)


@mcp.tool()
async def get_pipeline_runs(
    pipeline_name: Optional[str] = None,
    status: Optional[str] = None,
    top: int = 20,
) -> list:
    """
    Get Azure DevOps pipeline run history.

    Args:
        pipeline_name: Optional pipeline name filter
        status: Optional status filter (Succeeded, Failed, Cancelled)
        top: Max runs to return

    Returns:
        List of pipeline runs with status, duration, and error details.
    """
    client = get_azdo_client()
    return await azdo_tools.get_pipeline_runs(client, pipeline_name, status, top)


# =============================================================================
# FABRIC DATABASE TOOLS
# =============================================================================

@mcp.tool()
async def get_sample_data(
    table_name: str,
    layer: str = "silver",
    limit: int = 10,
) -> dict:
    """
    Get sample data from a Fabric table.

    Args:
        table_name: Table name (e.g., "silver_transactions", "FactSalesLine")
        layer: Data layer - "silver" or "gold"
        limit: Max rows to return (default 10)

    Returns:
        Table name, total_count, and sample_data rows.
    """
    client = get_fabric_client()
    return await fabric_tools.get_sample_data(client, table_name, layer, limit=limit)


@mcp.tool()
async def get_data_for_code_context(
    code_snippet: str,
    context_type: str = "transformation",
) -> dict:
    """
    Intelligently get sample data based on a code snippet.

    Analyzes the code to identify tables/columns and returns relevant data.

    Args:
        code_snippet: Code snippet to analyze
        context_type: "source", "transformation", or "destination"

    Returns:
        Identified tables, columns, and sample data for each.
    """
    client = get_fabric_client()
    return await fabric_tools.get_data_for_code_context(client, code_snippet, context_type)


@mcp.tool()
async def run_validation_query(
    validation_type: str,
    table_name: str,
    column_name: Optional[str] = None,
) -> dict:
    """
    Run data validation queries on a table.

    Args:
        validation_type: "null_check", "duplicate_check", "range_check", "foreign_key"
        table_name: Table to validate
        column_name: Specific column for the check

    Returns:
        Validation results with issues found.
    """
    client = get_fabric_client()
    return await fabric_tools.run_validation_query(client, validation_type, table_name, column_name)


@mcp.tool()
async def compare_layers(
    source_table: str,
    target_table: str,
    date_filter: Optional[str] = None,
) -> dict:
    """
    Compare data between silver and gold layers for reconciliation.

    Args:
        source_table: Silver layer table (e.g., "silver_line_items")
        target_table: Gold layer table (e.g., "FactSalesLine")
        date_filter: Optional date filter (YYYY-MM-DD)

    Returns:
        Row counts, totals, differences, and sample mismatches.
    """
    client = get_fabric_client()
    return await fabric_tools.compare_layers(client, source_table, target_table, date_filter=date_filter)


@mcp.tool()
async def get_quarantine_records(
    table_name: Optional[str] = None,
    error_type: Optional[str] = None,
    limit: int = 20,
) -> list:
    """
    Get records from the quarantine table for debugging.

    Args:
        table_name: Filter by source table
        error_type: Filter by error type
        limit: Max records to return

    Returns:
        Quarantined records with error details.
    """
    client = get_fabric_client()
    return await fabric_tools.get_quarantine_records(client, table_name, error_type, limit)


@mcp.tool()
async def get_etl_watermark_status(
    table_name: Optional[str] = None,
) -> list:
    """
    Get ETL watermark/checkpoint status.

    Args:
        table_name: Optional table name filter

    Returns:
        Watermark records with last_processed_timestamp, records_processed, status.
    """
    client = get_fabric_client()
    return await fabric_tools.get_etl_watermark_status(client, table_name)


# =============================================================================
# CODE ANALYSIS TOOLS
# =============================================================================

@mcp.tool()
async def parse_dataflow_m_code(m_code: str) -> dict:
    """
    Parse Power Query M code to extract structure and transformations.

    Args:
        m_code: Raw M code string

    Returns:
        Steps, source tables, output columns, transformations, and validations.
    """
    return await code_tools.parse_dataflow_m_code(m_code)


@mcp.tool()
async def parse_pipeline_json(pipeline_json: str) -> dict:
    """
    Parse ADF/Fabric pipeline JSON definition.

    Args:
        pipeline_json: JSON string of pipeline definition

    Returns:
        Activities, parameters, variables, dependency graph, dataflow refs.
    """
    return await code_tools.parse_pipeline_json(pipeline_json)


@mcp.tool()
async def analyze_transformation(
    code_snippet: str,
    code_type: str = "auto",
) -> dict:
    """
    Analyze a code snippet for potential issues and best practices.

    Args:
        code_snippet: Code to analyze
        code_type: "m_code", "pipeline_json", "sql", or "auto"

    Returns:
        Potential issues, best practices, and referenced objects.
    """
    return await code_tools.analyze_transformation(code_snippet, code_type)


@mcp.tool()
async def identify_issue_in_code(
    code_content: str,
    error_message: str,
) -> dict:
    """
    Given code and an error, identify the likely issue location.

    Args:
        code_content: Full code content
        error_message: Error message or issue description

    Returns:
        Issue location, root cause analysis, suggested fix, confidence.
    """
    return await code_tools.identify_issue_in_code(code_content, error_message)


# =============================================================================
# SCHEMA TOOLS
# =============================================================================

@mcp.tool()
async def get_table_schema(
    table_name: str,
    layer: str = "silver",
) -> dict:
    """
    Get table schema (column definitions) from Fabric.

    Args:
        table_name: Table name
        layer: "silver" or "gold"

    Returns:
        Table name and columns with types and nullability.
    """
    client = get_fabric_client()
    return await schema_tools.get_table_schema(client, table_name, layer)


@mcp.tool()
async def get_lineage(
    table_name: str,
    direction: str = "both",
) -> dict:
    """
    Get data lineage for a table.

    Args:
        table_name: Table to trace
        direction: "upstream", "downstream", or "both"

    Returns:
        Upstream sources, downstream targets, and dataflow name.
    """
    return await schema_tools.get_lineage(table_name, direction)


# =============================================================================
# RESOURCES
# =============================================================================

@mcp.resource("debug://tables/silver")
async def get_silver_tables_resource() -> str:
    """List of all silver layer tables with schemas"""
    client = get_fabric_client()
    tables = ["silver_transactions", "silver_line_items", "silver_customers",
              "silver_stores", "silver_products", "silver_payments"]
    schemas = {}
    for t in tables:
        schemas[t] = await client.get_table_schema(t, "dbo")
    return str(schemas)


@mcp.resource("debug://tables/gold")
async def get_gold_tables_resource() -> str:
    """List of all gold layer tables with schemas"""
    client = get_fabric_client()
    tables = ["FactSalesLine", "DimCustomer", "DimProduct", "DimStore"]
    schemas = {}
    for t in tables:
        schemas[t] = await client.get_table_schema(t, "gold")
    return str(schemas)


@mcp.resource("debug://etl/status")
async def get_etl_status_resource() -> str:
    """Current ETL watermark status for all tables"""
    client = get_fabric_client()
    data = await client.get_etl_watermark()
    return str(data)


# =============================================================================
# SERVER ENTRY POINT
# =============================================================================

def run_server():
    logger.info("Starting Pipeline Debug MCP Server...")
    mcp.run()


if __name__ == "__main__":
    run_server()
