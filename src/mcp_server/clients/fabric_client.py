"""
Fabric Data Warehouse Client for Pipeline Debug Agent

Handles connections to Microsoft Fabric SQL endpoint.
Provides debug-oriented queries: sample data, validation, reconciliation.
"""

import os
import logging
from typing import Optional, Any, Dict, List

logger = logging.getLogger(__name__)


class FabricDebugClient:
    """
    Client for querying Microsoft Fabric Data Warehouse with debug focus.

    Supports async operations and mock mode for development.
    """

    def __init__(
        self,
        connection_string: Optional[str] = None,
        server: Optional[str] = None,
        database: Optional[str] = None,
        use_azure_ad: bool = True,
    ):
        self.connection_string = connection_string or os.getenv("FABRIC_CONNECTION_STRING")
        self.server = server or os.getenv("FABRIC_WAREHOUSE_SERVER")
        self.database = database or os.getenv("FABRIC_WAREHOUSE_DATABASE")
        self.use_azure_ad = use_azure_ad
        self._connection = None
        self._mock_mode = not (self.connection_string or self.server)

        if self._mock_mode:
            logger.warning("Fabric client running in MOCK mode")

    def _build_connection_string(self) -> str:
        if self.connection_string:
            return self.connection_string
        return (
            f"Driver={{ODBC Driver 18 for SQL Server}};"
            f"Server={self.server};"
            f"Database={self.database};"
            f"Authentication=ActiveDirectoryInteractive;"
            f"Encrypt=yes;"
            f"TrustServerCertificate=no;"
        )

    async def execute_query(self, query: str, params: tuple = ()) -> List[Dict]:
        """Execute SQL query and return list of dictionaries."""
        if self._mock_mode:
            return await self._mock_execute(query, params)

        try:
            import pyodbc

            conn_str = self._build_connection_string()
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute(query, params)
                columns = [col[0] for col in cursor.description]
                return [dict(zip(columns, row)) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Query execution failed: {e}")
            raise

    async def get_sample_data(
        self,
        table_name: str,
        layer: str = "silver",
        filters: Optional[Dict[str, Any]] = None,
        columns: Optional[List[str]] = None,
        limit: int = 10,
    ) -> Dict[str, Any]:
        """Get sample data from a table with optional filters."""
        if self._mock_mode:
            return self._mock_sample_data(table_name, layer, filters, limit)

        schema = "gold" if layer == "gold" else "dbo"
        col_list = ", ".join(columns) if columns else "*"
        where_parts = []
        if filters:
            for col, val in filters.items():
                where_parts.append(f"{col} = '{val}'")
        where_clause = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

        count_query = f"SELECT COUNT(*) as cnt FROM {schema}.{table_name} {where_clause}"
        data_query = f"SELECT TOP {limit} {col_list} FROM {schema}.{table_name} {where_clause}"

        count_result = await self.execute_query(count_query)
        total = count_result[0]["cnt"] if count_result else 0
        rows = await self.execute_query(data_query)

        return {
            "table": f"{schema}.{table_name}",
            "total_count": total,
            "sample_data": rows,
        }

    async def run_validation(
        self,
        validation_type: str,
        table_name: str,
        column_name: Optional[str] = None,
        schema: str = "dbo",
    ) -> Dict[str, Any]:
        """Run data validation queries."""
        if self._mock_mode:
            return self._mock_validation(validation_type, table_name, column_name)

        if validation_type == "null_check" and column_name:
            query = f"""
                SELECT '{column_name}' as column_name,
                       COUNT(*) as null_count,
                       CAST(COUNT(*) * 100.0 / NULLIF((SELECT COUNT(*) FROM {schema}.{table_name}), 0) AS DECIMAL(5,2)) as null_pct
                FROM {schema}.{table_name}
                WHERE {column_name} IS NULL
            """
        elif validation_type == "duplicate_check" and column_name:
            query = f"""
                SELECT {column_name}, COUNT(*) as dup_count
                FROM {schema}.{table_name}
                GROUP BY {column_name}
                HAVING COUNT(*) > 1
                ORDER BY dup_count DESC
            """
        else:
            return {"error": f"Unsupported validation: {validation_type}"}

        results = await self.execute_query(query)
        return {"validation_type": validation_type, "table": table_name, "column": column_name, "results": results}

    async def compare_layers(
        self,
        source_table: str,
        target_table: str,
        join_keys: List[str],
        compare_columns: List[str],
        date_filter: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compare data between silver and gold layers."""
        if self._mock_mode:
            return self._mock_compare_layers(source_table, target_table, date_filter)

        date_clause_silver = f"WHERE business_date = '{date_filter}'" if date_filter else ""
        date_clause_gold = (
            f"WHERE dd.full_date = '{date_filter}'"
            if date_filter and target_table.startswith("Fact")
            else ""
        )

        query = f"""
            WITH src AS (
                SELECT COUNT(*) as cnt, SUM(CAST(line_net_amount AS DECIMAL(18,2))) as total
                FROM dbo.{source_table} {date_clause_silver}
            ),
            tgt AS (
                SELECT COUNT(*) as cnt, SUM(CAST(net_amount AS DECIMAL(18,2))) as total
                FROM gold.{target_table} f
                JOIN gold.DimDate dd ON f.date_key = dd.date_key
                {date_clause_gold}
            )
            SELECT
                src.cnt as source_count, tgt.cnt as target_count,
                src.cnt - tgt.cnt as count_diff,
                src.total as source_total, tgt.total as target_total,
                CAST(src.total - tgt.total AS DECIMAL(18,2)) as amount_diff
            FROM src CROSS JOIN tgt
        """
        results = await self.execute_query(query)
        return {"source_table": source_table, "target_table": target_table, "comparison": results}

    async def get_quarantine_records(
        self,
        table_name: Optional[str] = None,
        error_type: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict]:
        """Get records from quarantine table for debugging."""
        if self._mock_mode:
            return self._mock_quarantine(table_name, error_type, limit)

        filters = []
        if table_name:
            filters.append(f"source_table = '{table_name}'")
        if error_type:
            filters.append(f"error_type = '{error_type}'")
        where = f"WHERE {' AND '.join(filters)}" if filters else ""

        query = f"SELECT TOP {limit} * FROM dbo.silver_quarantine {where} ORDER BY ingestion_timestamp DESC"
        return await self.execute_query(query)

    async def get_etl_watermark(
        self,
        table_name: Optional[str] = None,
    ) -> List[Dict]:
        """Get ETL watermark status for incremental loads."""
        if self._mock_mode:
            return self._mock_watermark(table_name)

        where = f"WHERE table_name = '{table_name}'" if table_name else ""
        query = f"SELECT * FROM dbo.silver_etl_watermark {where} ORDER BY last_processed_timestamp DESC"
        return await self.execute_query(query)

    async def get_table_schema(
        self,
        table_name: str,
        schema: str = "dbo",
    ) -> Dict[str, Any]:
        """Get table schema from INFORMATION_SCHEMA."""
        if self._mock_mode:
            return self._mock_table_schema(table_name, schema)

        query = f"""
            SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, CHARACTER_MAXIMUM_LENGTH,
                   NUMERIC_PRECISION, NUMERIC_SCALE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = '{table_name}' AND TABLE_SCHEMA = '{schema}'
            ORDER BY ORDINAL_POSITION
        """
        columns = await self.execute_query(query)
        return {"table_name": f"{schema}.{table_name}", "columns": columns}

    # =========================================================================
    # MOCK RESPONSES
    # =========================================================================

    def _mock_sample_data(
        self, table_name: str, layer: str, filters: Optional[Dict], limit: int
    ) -> Dict[str, Any]:
        logger.info(f"MOCK: sample_data({table_name}, {layer})")

        mock_tables = {
            "silver_transactions": {
                "total_count": 12450,
                "sample_data": [
                    {"invoice_no": "INV-2026-WEB-10005", "transaction_status": "COMPLETED", "store_no": "WEB-STORE-001", "customer_id": "CUST-556677", "transaction_datetime": "2026-02-09T09:05:20", "exchange_rate": 1.0, "gross_amount": 6998.00, "net_before_tax": 6298.00, "final_payable": 6885.76, "is_valid_record": True},
                    {"invoice_no": "INV-2026-STR-20031", "transaction_status": "COMPLETED", "store_no": "STR-001", "customer_id": "CUST-112233", "transaction_datetime": "2026-02-09T10:15:00", "exchange_rate": 1.0, "gross_amount": 3499.00, "net_before_tax": 3149.10, "final_payable": 3449.10, "is_valid_record": True},
                    {"invoice_no": "INV-2026-STR-20032", "transaction_status": None, "store_no": "STR-002", "customer_id": None, "transaction_datetime": "2026-02-09T11:30:00", "exchange_rate": None, "gross_amount": 1999.00, "net_before_tax": 1799.10, "final_payable": 1979.10, "is_valid_record": False},
                ],
            },
            "silver_line_items": {
                "total_count": 38200,
                "sample_data": [
                    {"invoice_no": "INV-2026-WEB-10005", "line_item_no": 1, "sku": "DRS-W-FLR-S", "product_name": "Women Floral Print Dress", "quantity": 1, "line_net_amount": 3149.10, "line_tax_amount": 377.89},
                    {"invoice_no": "INV-2026-WEB-10005", "line_item_no": 2, "sku": "SHO-W-SNK-38", "product_name": "Women White Sneakers", "quantity": 1, "line_net_amount": 3149.10, "line_tax_amount": 377.89},
                    {"invoice_no": "INV-2026-STR-20031", "line_item_no": 1, "sku": "KRT-W-WHT-S", "product_name": "Cotton Kurta Set", "quantity": 1, "line_net_amount": 3149.10, "line_tax_amount": 377.89},
                    {"invoice_no": "INV-2026-STR-20032", "line_item_no": 1, "sku": None, "product_name": "Unknown Product", "quantity": 1, "line_net_amount": 1799.10, "line_tax_amount": 215.89},
                ],
            },
            "silver_quarantine": {
                "total_count": 55,
                "sample_data": [
                    {"quarantine_id": "Q-001", "source_table": "silver_transactions", "invoice_no": "INV-2026-STR-20032", "error_type": "VALIDATION_FAILED", "error_detail": "transaction_status is NULL", "original_data": '{"invoice_no":"INV-2026-STR-20032","transaction_status":null}', "ingestion_timestamp": "2026-02-09T12:00:00"},
                    {"quarantine_id": "Q-002", "source_table": "silver_line_items", "invoice_no": "INV-2026-STR-20032", "error_type": "NULL_SKU", "error_detail": "sku is NULL for line_item_no 1", "original_data": '{"invoice_no":"INV-2026-STR-20032","sku":null}', "ingestion_timestamp": "2026-02-09T12:00:01"},
                ],
            },
            "FactSalesLine": {
                "total_count": 37800,
                "sample_data": [
                    {"date_key": 20260209, "store_key": 1, "customer_key": 556, "product_key": 101, "invoice_number": "INV-2026-WEB-10005", "quantity": 1, "net_amount": 3149.10, "gross_amount": 3499.00, "discount_amount": 349.90},
                    {"date_key": 20260209, "store_key": 1, "customer_key": 556, "product_key": 205, "invoice_number": "INV-2026-WEB-10005", "quantity": 1, "net_amount": 3149.10, "gross_amount": 3499.00, "discount_amount": 349.90},
                ],
            },
        }

        default = {"total_count": 0, "sample_data": []}
        result = mock_tables.get(table_name, default)
        schema = "gold" if layer == "gold" else "dbo"
        return {"table": f"{schema}.{table_name}", **result}

    def _mock_validation(
        self, validation_type: str, table_name: str, column_name: Optional[str]
    ) -> Dict[str, Any]:
        logger.info(f"MOCK: validation({validation_type}, {table_name}, {column_name})")

        if validation_type == "null_check":
            return {
                "validation_type": "null_check",
                "table": table_name,
                "column": column_name,
                "results": [
                    {"column_name": column_name or "exchange_rate", "null_count": 23, "null_pct": 0.18}
                ],
            }
        if validation_type == "duplicate_check":
            return {
                "validation_type": "duplicate_check",
                "table": table_name,
                "column": column_name,
                "results": [
                    {column_name or "invoice_no": "INV-2026-STR-20032", "dup_count": 3},
                    {column_name or "invoice_no": "INV-2026-WEB-10099", "dup_count": 2},
                ],
            }
        return {"validation_type": validation_type, "table": table_name, "results": []}

    def _mock_compare_layers(
        self, source: str, target: str, date_filter: Optional[str]
    ) -> Dict[str, Any]:
        logger.info(f"MOCK: compare_layers({source}, {target})")
        return {
            "source_table": source,
            "target_table": target,
            "comparison": [
                {
                    "source_count": 1302,
                    "target_count": 1247,
                    "count_diff": 55,
                    "source_total": 4520000.00,
                    "target_total": 4385000.00,
                    "amount_diff": 135000.00,
                }
            ],
            "missing_in_target_sample": [
                {"invoice_no": "INV-2026-STR-20032", "sku": None, "line_net_amount": 1799.10, "reason": "NULL sku dropped by gold transformation"},
                {"invoice_no": "INV-2026-STR-20045", "sku": None, "line_net_amount": 2499.00, "reason": "NULL sku dropped by gold transformation"},
                {"invoice_no": "INV-2026-WEB-10099", "sku": "", "line_net_amount": 899.00, "reason": "Empty sku treated as invalid"},
            ],
        }

    def _mock_quarantine(
        self, table_name: Optional[str], error_type: Optional[str], limit: int
    ) -> List[Dict]:
        logger.info(f"MOCK: quarantine({table_name})")
        return [
            {"quarantine_id": "Q-001", "source_table": "silver_transactions", "invoice_no": "INV-2026-STR-20032", "error_type": "VALIDATION_FAILED", "error_detail": "transaction_status is NULL", "ingestion_timestamp": "2026-02-09T12:00:00"},
            {"quarantine_id": "Q-002", "source_table": "silver_line_items", "invoice_no": "INV-2026-STR-20032", "error_type": "NULL_SKU", "error_detail": "sku is NULL for line_item_no 1", "ingestion_timestamp": "2026-02-09T12:00:01"},
            {"quarantine_id": "Q-003", "source_table": "silver_line_items", "invoice_no": "INV-2026-STR-20045", "error_type": "NULL_SKU", "error_detail": "sku is NULL for line_item_no 1", "ingestion_timestamp": "2026-02-09T12:01:00"},
        ]

    def _mock_watermark(self, table_name: Optional[str]) -> List[Dict]:
        return [
            {"table_name": "silver_transactions", "last_processed_timestamp": "2026-02-12T06:45:00", "records_processed": 1250, "status": "SUCCESS", "batch_id": "BATCH-20260212-060000"},
            {"table_name": "silver_line_items", "last_processed_timestamp": "2026-02-12T06:45:00", "records_processed": 3420, "status": "SUCCESS", "batch_id": "BATCH-20260212-060000"},
            {"table_name": "silver_customers", "last_processed_timestamp": "2026-02-12T06:45:00", "records_processed": 890, "status": "SUCCESS", "batch_id": "BATCH-20260212-060000"},
        ]

    def _mock_table_schema(self, table_name: str, schema: str) -> Dict[str, Any]:
        schemas = {
            "silver_transactions": [
                {"COLUMN_NAME": "invoice_no", "DATA_TYPE": "varchar", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "transaction_type", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "transaction_status", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "transaction_datetime", "DATA_TYPE": "datetime2", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "store_no", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "customer_id", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "exchange_rate", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES", "NUMERIC_PRECISION": 18, "NUMERIC_SCALE": 6},
                {"COLUMN_NAME": "gross_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES", "NUMERIC_PRECISION": 18, "NUMERIC_SCALE": 2},
                {"COLUMN_NAME": "net_before_tax", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "final_payable", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "is_valid_record", "DATA_TYPE": "bit", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "ingestion_timestamp", "DATA_TYPE": "datetimezone", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "batch_id", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "record_hash", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
            ],
            "silver_line_items": [
                {"COLUMN_NAME": "invoice_no", "DATA_TYPE": "varchar", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "line_item_no", "DATA_TYPE": "int", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "sku", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "product_name", "DATA_TYPE": "varchar", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "quantity", "DATA_TYPE": "int", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "line_net_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "line_tax_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
            ],
            "FactSalesLine": [
                {"COLUMN_NAME": "date_key", "DATA_TYPE": "int", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "store_key", "DATA_TYPE": "int", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "customer_key", "DATA_TYPE": "int", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "product_key", "DATA_TYPE": "int", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "invoice_number", "DATA_TYPE": "varchar", "IS_NULLABLE": "NO"},
                {"COLUMN_NAME": "quantity", "DATA_TYPE": "int", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "net_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "gross_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
                {"COLUMN_NAME": "discount_amount", "DATA_TYPE": "decimal", "IS_NULLABLE": "YES"},
            ],
        }
        return {
            "table_name": f"{schema}.{table_name}",
            "columns": schemas.get(table_name, [{"COLUMN_NAME": "unknown", "DATA_TYPE": "unknown", "IS_NULLABLE": "YES"}]),
        }

    async def close(self):
        if self._connection:
            self._connection.close()
            self._connection = None
