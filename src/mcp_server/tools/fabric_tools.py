"""
Fabric Database MCP Tools

Exposes debug-oriented database operations as MCP tools:
- get_sample_data: Retrieve sample rows from silver/gold tables
- get_data_for_code_context: Intelligently get data based on code snippet
- run_validation_query: Run data quality checks
- compare_layers: Compare silver vs gold for reconciliation
- get_quarantine_records: Get failed/rejected records
- get_etl_watermark_status: Get incremental load status
"""

import re
import json
from typing import Optional, List, Dict, Any
from ..clients.fabric_client import FabricDebugClient


async def get_sample_data(
    client: FabricDebugClient,
    table_name: str,
    layer: str = "silver",
    filters: Optional[Dict[str, Any]] = None,
    columns: Optional[List[str]] = None,
    limit: int = 10,
) -> Dict[str, Any]:
    """
    Get sample data from a Fabric table.

    Args:
        client: Fabric client instance
        table_name: Table name (e.g., "silver_transactions", "FactSalesLine")
        layer: Data layer - "silver" or "gold"
        filters: Optional column filters {"column": "value"}
        columns: Optional specific columns to return
        limit: Max rows to return (default 10)

    Returns:
        Dictionary with table name, schema, sample_data rows, and total_count.
    """
    return await client.get_sample_data(table_name, layer, filters, columns, limit)


async def get_data_for_code_context(
    client: FabricDebugClient,
    code_snippet: str,
    context_type: str = "transformation",
) -> Dict[str, Any]:
    """
    Intelligently get sample data based on code context.

    Analyzes the code snippet to identify tables/columns referenced
    and returns relevant sample data.

    Args:
        client: Fabric client instance
        code_snippet: Code snippet to analyze
        context_type: "source", "transformation", or "destination"

    Returns:
        Dictionary with identified_tables, identified_columns, and sample_data.
    """
    # Extract table references from code
    tables = _extract_tables_from_code(code_snippet)
    columns = _extract_columns_from_code(code_snippet)

    result = {
        "identified_tables": tables,
        "identified_columns": columns,
        "context_type": context_type,
        "sample_data": {},
    }

    # Fetch sample data for each identified table
    for table in tables:
        layer = "gold" if table.startswith(("Dim", "Fact")) else "silver"
        try:
            data = await client.get_sample_data(table, layer, limit=5)
            result["sample_data"][table] = data
        except Exception as e:
            result["sample_data"][table] = {"error": str(e)}

    return result


async def run_validation_query(
    client: FabricDebugClient,
    validation_type: str,
    table_name: str,
    column_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run data validation queries on a table.

    Args:
        client: Fabric client instance
        validation_type: "null_check", "duplicate_check", "range_check",
                        "foreign_key", or "type_mismatch"
        table_name: Table to validate
        column_name: Specific column for the check

    Returns:
        Validation results with issue details.
    """
    schema = "gold" if table_name.startswith(("Dim", "Fact")) else "dbo"
    return await client.run_validation(validation_type, table_name, column_name, schema)


async def compare_layers(
    client: FabricDebugClient,
    source_table: str,
    target_table: str,
    join_keys: Optional[List[str]] = None,
    compare_columns: Optional[List[str]] = None,
    date_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Compare data between silver and gold layers for reconciliation.

    Args:
        client: Fabric client instance
        source_table: Silver layer table name
        target_table: Gold layer table name
        join_keys: Columns to join on
        compare_columns: Columns to compare values
        date_filter: Optional date filter (YYYY-MM-DD)

    Returns:
        Comparison with source_count, target_count, count_diff,
        amount totals, and sample mismatches.
    """
    keys = join_keys or ["invoice_no"]
    cols = compare_columns or ["line_net_amount"]
    return await client.compare_layers(source_table, target_table, keys, cols, date_filter)


async def get_quarantine_records(
    client: FabricDebugClient,
    table_name: Optional[str] = None,
    error_type: Optional[str] = None,
    limit: int = 20,
) -> List[Dict]:
    """
    Get records from quarantine table for debugging.

    Args:
        client: Fabric client instance
        table_name: Filter by source table
        error_type: Filter by error type
        limit: Max records to return

    Returns:
        List of quarantined records with error details.
    """
    return await client.get_quarantine_records(table_name, error_type, limit)


async def get_etl_watermark_status(
    client: FabricDebugClient,
    table_name: Optional[str] = None,
) -> List[Dict]:
    """
    Get ETL watermark/checkpoint status for incremental loads.

    Args:
        client: Fabric client instance
        table_name: Optional table name filter

    Returns:
        Watermark records with last_processed_timestamp, records_processed, status.
    """
    return await client.get_etl_watermark(table_name)


# =============================================================================
# HELPERS
# =============================================================================

def _extract_tables_from_code(code: str) -> List[str]:
    """Extract table names referenced in code."""
    tables = set()
    # Silver tables
    for match in re.finditer(r'(silver_\w+)', code, re.IGNORECASE):
        tables.add(match.group(1))
    # Gold tables
    for match in re.finditer(r'(gold\.)?(Dim\w+|Fact\w+)', code):
        tables.add(match.group(2))
    # Bronze paths
    for match in re.finditer(r'bronze/(\w+)', code):
        tables.add(f"bronze_{match.group(1)}")
    return list(tables)


def _extract_columns_from_code(code: str) -> List[str]:
    """Extract column names referenced in code."""
    columns = set()
    # [column_name] pattern in M code
    for match in re.finditer(r'\[(\w+)\]', code):
        columns.add(match.group(1))
    # "column_name" in quotes
    for match in re.finditer(r'"(\w+_\w+)"', code):
        columns.add(match.group(1))
    return list(columns)
