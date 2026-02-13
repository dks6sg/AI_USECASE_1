"""
Schema & Lineage MCP Tools

Exposes schema inspection and data lineage tools:
- get_table_schema: Get column definitions for a table
- get_lineage: Trace data lineage upstream/downstream
"""

from typing import Optional, Dict, List, Any
from ..clients.fabric_client import FabricDebugClient


async def get_table_schema(
    client: FabricDebugClient,
    table_name: str,
    layer: str = "silver",
) -> Dict[str, Any]:
    """
    Get table schema (column definitions) from Fabric.

    Args:
        client: Fabric client instance
        table_name: Table name
        layer: "silver" or "gold"

    Returns:
        Dictionary with table_name and columns list (name, type, nullable).
    """
    schema = "gold" if layer == "gold" else "dbo"
    return await client.get_table_schema(table_name, schema)


async def get_lineage(
    table_name: str,
    direction: str = "both",
) -> Dict[str, Any]:
    """
    Get data lineage for a table (static mapping).

    Traces data flow from bronze -> silver -> gold layers.

    Args:
        table_name: Table to trace lineage for
        direction: "upstream", "downstream", or "both"

    Returns:
        Dictionary with upstream sources, downstream targets,
        and the transformations applied at each step.
    """
    lineage = _get_lineage_map()
    table_lineage = lineage.get(table_name, {})

    result = {"table": table_name}

    if direction in ("upstream", "both"):
        result["upstream"] = table_lineage.get("upstream", [])

    if direction in ("downstream", "both"):
        result["downstream"] = table_lineage.get("downstream", [])

    result["dataflow"] = table_lineage.get("dataflow", "unknown")
    return result


def _get_lineage_map() -> Dict[str, Any]:
    """Static lineage mapping for the retail data pipeline."""
    return {
        # Silver layer lineage
        "silver_transactions": {
            "upstream": [
                {"table": "bronze/retail_transactions", "type": "source", "format": "JSON"},
            ],
            "downstream": [
                {"table": "silver_line_items", "type": "derived"},
                {"table": "silver_payments", "type": "derived"},
                {"table": "silver_fulfillment", "type": "derived"},
                {"table": "gold.FactSalesLine", "type": "dimension_lookup"},
            ],
            "dataflow": "DF_Bronze_To_Silver_Transactions",
        },
        "silver_line_items": {
            "upstream": [
                {"table": "bronze/retail_transactions", "type": "source", "format": "JSON"},
                {"table": "silver_transactions", "type": "parent"},
            ],
            "downstream": [
                {"table": "silver_products", "type": "derived"},
                {"table": "gold.FactSalesLine", "type": "fact_load"},
            ],
            "dataflow": "DF_Bronze_To_Silver_LineItems",
        },
        "silver_customers": {
            "upstream": [
                {"table": "bronze/retail_transactions", "type": "source", "format": "JSON"},
            ],
            "downstream": [
                {"table": "gold.DimCustomer", "type": "dimension_load"},
            ],
            "dataflow": "DF_Bronze_To_Silver_Customers",
        },
        "silver_stores": {
            "upstream": [
                {"table": "bronze/retail_transactions", "type": "source", "format": "JSON"},
            ],
            "downstream": [
                {"table": "gold.DimStore", "type": "dimension_load"},
            ],
            "dataflow": "DF_Bronze_To_Silver_Stores",
        },
        "silver_products": {
            "upstream": [
                {"table": "silver_line_items", "type": "derived"},
            ],
            "downstream": [
                {"table": "gold.DimProduct", "type": "dimension_load"},
            ],
            "dataflow": "DF_Bronze_To_Silver_Products",
        },
        "silver_payments": {
            "upstream": [
                {"table": "bronze/retail_transactions", "type": "source", "format": "JSON"},
                {"table": "silver_transactions", "type": "parent"},
            ],
            "downstream": [
                {"table": "gold.FactPayment", "type": "fact_load"},
            ],
            "dataflow": "DF_Bronze_To_Silver_Payments",
        },
        "silver_quarantine": {
            "upstream": [
                {"table": "silver_transactions", "type": "validation_reject"},
                {"table": "silver_line_items", "type": "validation_reject"},
            ],
            "downstream": [],
            "dataflow": "multiple (validation failures from any dataflow)",
        },
        # Gold layer lineage
        "FactSalesLine": {
            "upstream": [
                {"table": "silver_line_items", "type": "fact_source"},
                {"table": "gold.DimDate", "type": "dimension_lookup"},
                {"table": "gold.DimStore", "type": "dimension_lookup"},
                {"table": "gold.DimCustomer", "type": "dimension_lookup"},
                {"table": "gold.DimProduct", "type": "dimension_lookup"},
            ],
            "downstream": [],
            "dataflow": "DF_Silver_To_Gold_FactSalesLine",
        },
        "DimCustomer": {
            "upstream": [
                {"table": "silver_customers", "type": "dimension_source"},
            ],
            "downstream": [
                {"table": "gold.FactSalesLine", "type": "used_by"},
            ],
            "dataflow": "DF_Silver_To_Gold_DimCustomer",
        },
        "DimProduct": {
            "upstream": [
                {"table": "silver_products", "type": "dimension_source"},
            ],
            "downstream": [
                {"table": "gold.FactSalesLine", "type": "used_by"},
            ],
            "dataflow": "DF_Silver_To_Gold_DimProduct",
        },
        "DimStore": {
            "upstream": [
                {"table": "silver_stores", "type": "dimension_source"},
            ],
            "downstream": [
                {"table": "gold.FactSalesLine", "type": "used_by"},
            ],
            "dataflow": "DF_Silver_To_Gold_DimStore",
        },
    }
