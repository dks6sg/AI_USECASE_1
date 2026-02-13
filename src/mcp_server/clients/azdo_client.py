"""
Azure DevOps REST API Client

Provides access to:
- Repository files (dataflow M code, pipeline JSON, notebooks)
- Work items (bugs, tasks, user stories)
- Code search
- Commit history
- Pipeline runs
"""

import logging
import json
import base64
from typing import Optional, Any, Dict, List

logger = logging.getLogger(__name__)


class AzureDevOpsClient:
    """
    Client for Azure DevOps REST API.

    Supports both real API calls and mock mode for testing.
    """

    def __init__(
        self,
        organization: str = "",
        project: str = "",
        repository: str = "fabric-adf-gen2-project",
        pat: str = "",
        api_version: str = "7.0",
        mock_mode: bool = True,
    ):
        self.organization = organization
        self.project = project
        self.repository = repository
        self.pat = pat
        self.api_version = api_version
        self._mock_mode = mock_mode or not pat

        if self._mock_mode:
            logger.warning("AzDO client running in MOCK mode")

        self._base_url = f"https://dev.azure.com/{organization}/{project}/_apis"
        self._headers = self._build_headers()

    def _build_headers(self) -> dict:
        if not self.pat:
            return {}
        encoded = base64.b64encode(f":{self.pat}".encode()).decode()
        return {
            "Authorization": f"Basic {encoded}",
            "Content-Type": "application/json",
        }

    # =========================================================================
    # REPOSITORY / CODE FILES
    # =========================================================================

    async def get_file_content(
        self,
        file_path: str,
        branch: str = "main",
    ) -> Dict[str, Any]:
        """Get a file from the repository."""
        if self._mock_mode:
            return self._mock_get_file(file_path, branch)

        import httpx

        url = (
            f"{self._base_url}/git/repositories/{self.repository}/items"
            f"?path={file_path}&versionDescriptor.version={branch}"
            f"&includeContent=true&api-version={self.api_version}"
        )
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=self._headers)
            resp.raise_for_status()
            return resp.json()

    async def search_code(
        self,
        search_query: str,
        file_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Search code in the repository."""
        if self._mock_mode:
            return self._mock_search_code(search_query, file_filter)

        import httpx

        url = (
            f"https://almsearch.dev.azure.com/{self.organization}/{self.project}"
            f"/_apis/search/codesearchresults?api-version={self.api_version}"
        )
        body = {
            "searchText": search_query,
            "$top": 25,
            "filters": {
                "Repository": [self.repository],
            },
        }
        if file_filter:
            body["filters"]["Path"] = [file_filter]

        async with httpx.AsyncClient() as client:
            resp = await client.post(url, headers=self._headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data.get("results", [])

    async def get_recent_commits(
        self,
        file_path: Optional[str] = None,
        top: int = 20,
    ) -> List[Dict[str, Any]]:
        """Get recent commits, optionally filtered by file."""
        if self._mock_mode:
            return self._mock_get_commits(file_path)

        import httpx

        url = (
            f"{self._base_url}/git/repositories/{self.repository}/commits"
            f"?searchCriteria.$top={top}&api-version={self.api_version}"
        )
        if file_path:
            url += f"&searchCriteria.itemPath={file_path}"

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=self._headers)
            resp.raise_for_status()
            data = resp.json()
            return data.get("value", [])

    # =========================================================================
    # WORK ITEMS
    # =========================================================================

    async def get_work_item(self, work_item_id: int) -> Dict[str, Any]:
        """Get a work item by ID."""
        if self._mock_mode:
            return self._mock_get_work_item(work_item_id)

        import httpx

        url = (
            f"{self._base_url}/wit/workitems/{work_item_id}"
            f"?$expand=relations&api-version={self.api_version}"
        )
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=self._headers)
            resp.raise_for_status()
            return resp.json()

    async def query_work_items(
        self,
        wiql: str,
    ) -> List[Dict[str, Any]]:
        """Run a WIQL query for work items."""
        if self._mock_mode:
            return self._mock_query_work_items(wiql)

        import httpx

        url = f"{self._base_url}/wit/wiql?api-version={self.api_version}"
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                url, headers=self._headers, json={"query": wiql}
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("workItems", [])

    # =========================================================================
    # PIPELINE RUNS
    # =========================================================================

    async def get_pipeline_runs(
        self,
        pipeline_name: Optional[str] = None,
        status: Optional[str] = None,
        top: int = 20,
    ) -> List[Dict[str, Any]]:
        """Get pipeline run history."""
        if self._mock_mode:
            return self._mock_get_pipeline_runs(pipeline_name, status)

        import httpx

        url = (
            f"{self._base_url}/pipelines?api-version={self.api_version}"
        )
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=self._headers)
            resp.raise_for_status()
            return resp.json().get("value", [])

    # =========================================================================
    # MOCK RESPONSES
    # =========================================================================

    def _mock_get_file(self, file_path: str, branch: str) -> Dict[str, Any]:
        logger.info(f"MOCK: get_file({file_path}, {branch})")

        if "mashup.pq" in file_path or "dataflow" in file_path.lower():
            return {
                "file_path": file_path,
                "type": "dataflow_m_code",
                "content": MOCK_M_CODE,
                "last_commit": {
                    "id": "abc123def",
                    "author": "deepak.singh@company.com",
                    "date": "2026-02-10T14:30:00Z",
                    "message": "fix: handle null exchange_rate in silver transactions",
                },
            }

        if "pipeline" in file_path.lower():
            return {
                "file_path": file_path,
                "type": "pipeline_json",
                "content": MOCK_PIPELINE_JSON,
                "last_commit": {
                    "id": "def456ghi",
                    "author": "deepak.singh@company.com",
                    "date": "2026-02-08T10:15:00Z",
                    "message": "feat: add retry policy to bronze-to-silver orchestrator",
                },
            }

        return {
            "file_path": file_path,
            "type": "unknown",
            "content": "-- File content placeholder --",
            "last_commit": {
                "id": "ghi789jkl",
                "author": "unknown",
                "date": "2026-01-15T09:00:00Z",
                "message": "initial commit",
            },
        }

    def _mock_search_code(
        self, query: str, file_filter: Optional[str]
    ) -> List[Dict[str, Any]]:
        logger.info(f"MOCK: search_code({query})")
        return [
            {
                "file_path": "definitions/dataflows/fabric-export/DF_Bronze_To_Silver_Transactions/mashup.pq",
                "line_number": 42,
                "context": f'    // ... {query} found in transformation step ...\n    AddValidation = Table.AddColumn(prev, "is_valid", each [{query}] <> null)',
                "match": query,
            },
            {
                "file_path": "definitions/dataflows/fabric-export/DF_Bronze_To_Silver_LineItems/mashup.pq",
                "line_number": 78,
                "context": f"    RenameColumns = Table.RenameColumns(prev, {{{{...{query}...}}}})",
                "match": query,
            },
        ]

    def _mock_get_commits(
        self, file_path: Optional[str]
    ) -> List[Dict[str, Any]]:
        logger.info(f"MOCK: get_commits({file_path})")
        return [
            {
                "commitId": "abc123def456",
                "author": {"name": "Deepak Singh", "email": "deepak.singh@company.com", "date": "2026-02-10T14:30:00Z"},
                "comment": "fix: handle null exchange_rate in silver transactions",
                "changeCounts": {"Add": 0, "Edit": 2, "Delete": 0},
            },
            {
                "commitId": "def456ghi789",
                "author": {"name": "Deepak Singh", "email": "deepak.singh@company.com", "date": "2026-02-08T10:15:00Z"},
                "comment": "feat: add retry policy to bronze-to-silver orchestrator",
                "changeCounts": {"Add": 1, "Edit": 3, "Delete": 0},
            },
            {
                "commitId": "ghi789jkl012",
                "author": {"name": "Neha Mohanty", "email": "neha.mohanty@company.com", "date": "2026-02-05T16:45:00Z"},
                "comment": "feat: add silver_quarantine table for failed validations",
                "changeCounts": {"Add": 3, "Edit": 1, "Delete": 0},
            },
        ]

    def _mock_get_work_item(self, work_item_id: int) -> Dict[str, Any]:
        logger.info(f"MOCK: get_work_item({work_item_id})")
        return {
            "id": work_item_id,
            "fields": {
                "System.WorkItemType": "Bug",
                "System.Title": "FactSalesLine row count mismatch with silver_line_items for 2026-02-09",
                "System.Description": (
                    "<p>Gold layer FactSalesLine has 1,247 rows for 2026-02-09 "
                    "but silver_line_items has 1,302 rows for the same date. "
                    "55 rows are missing in gold.</p>"
                    "<p><b>Impact:</b> Daily sales dashboard showing lower revenue.</p>"
                    "<p><b>Steps to reproduce:</b></p>"
                    "<ol>"
                    "<li>Compare SELECT COUNT(*) from silver_line_items WHERE business_date='2026-02-09'</li>"
                    "<li>vs SELECT COUNT(*) from gold.FactSalesLine f JOIN gold.DimDate d ON f.date_key=d.date_key WHERE d.full_date='2026-02-09'</li>"
                    "</ol>"
                    "<p>Suspect the issue is in DF_Silver_To_Gold_FactSalesLine dataflow "
                    "where null sku values are being dropped instead of handled.</p>"
                ),
                "System.State": "Active",
                "System.AssignedTo": {"displayName": "Deepak Singh", "uniqueName": "deepak.singh@company.com"},
                "System.Tags": "data-quality; gold-layer; P1",
                "System.CreatedDate": "2026-02-10T09:00:00Z",
                "Microsoft.VSTS.Common.Priority": 1,
            },
            "relations": [
                {
                    "rel": "ArtifactLink",
                    "url": "vstfs:///Git/Commit/abc123def456",
                    "attributes": {"name": "Fixed in Commit"},
                },
            ],
        }

    def _mock_query_work_items(self, wiql: str) -> List[Dict[str, Any]]:
        logger.info(f"MOCK: query_work_items")
        return [
            {"id": 101, "url": "..."},
            {"id": 102, "url": "..."},
        ]

    def _mock_get_pipeline_runs(
        self, pipeline_name: Optional[str], status: Optional[str]
    ) -> List[Dict[str, Any]]:
        logger.info(f"MOCK: get_pipeline_runs({pipeline_name}, {status})")
        return [
            {
                "id": 501,
                "name": "PL_Bronze_To_Silver_Orchestrator",
                "state": "completed",
                "result": "succeeded",
                "createdDate": "2026-02-12T06:00:00Z",
                "finishedDate": "2026-02-12T06:45:00Z",
            },
            {
                "id": 500,
                "name": "PL_Bronze_To_Silver_Orchestrator",
                "state": "completed",
                "result": "failed",
                "createdDate": "2026-02-11T06:00:00Z",
                "finishedDate": "2026-02-11T06:22:00Z",
                "error": "Dataflow DF_Bronze_To_Silver_Transactions failed: Column 'exchange_rate' contains null values that cannot be converted to Decimal",
            },
            {
                "id": 499,
                "name": "PL_Silver_To_Gold_Orchestrator",
                "state": "completed",
                "result": "succeeded",
                "createdDate": "2026-02-10T07:00:00Z",
                "finishedDate": "2026-02-10T07:35:00Z",
            },
        ]


# =============================================================================
# MOCK DATA CONSTANTS
# =============================================================================

MOCK_M_CODE = r"""let
    // Step 1: Connect to Lakehouse bronze layer
    Bronze_Source = Lakehouse.Contents(null){[workspaceId = WorkspaceId]}[Data]{[lakehouseId = LakehouseId]}[Data],
    Bronze_Files = Bronze_Source{[Id = "bronze/retail_transactions"]}[Data],

    // Step 2: Filter by date partitions
    FilterDates = Table.SelectRows(Bronze_Files, each Text.StartsWith([Name], "date=")),
    ExpandFolders = Table.ExpandTableColumn(FilterDates, "Content", {"Name", "Content"}),

    // Step 3: Parse JSON documents
    ParseJSON = Table.TransformColumns(ExpandFolders, {{"Content", Json.Document}}),
    ExpandTransaction = Table.ExpandRecordColumn(ParseJSON, "Content",
        {"EventId", "InvoiceNumber", "TransactionType", "TransactionStatus",
         "TransactionDatetime", "Store", "Customer", "TransactionTotals",
         "Currency", "Channel", "Metadata"}),

    // Step 4: Extract store and customer references
    ExpandStore = Table.ExpandRecordColumn(ExpandTransaction, "Store",
        {"StoreNumber", "StoreName", "StoreType"}),
    ExpandCustomer = Table.ExpandRecordColumn(ExpandStore, "Customer",
        {"CustomerId", "CustomerType"}),

    // Step 5: Extract currency info
    ExpandCurrency = Table.ExpandRecordColumn(ExpandCustomer, "Currency",
        {"TransactionCurrency", "BaseCurrency", "ExchangeRate"}),

    // Step 6: Extract totals
    ExpandTotals = Table.ExpandRecordColumn(ExpandCurrency, "TransactionTotals",
        {"GrossAmount", "TotalDiscount", "NetBeforeTax", "TaxAmount", "FinalPayable"}),

    // Step 7: Rename to snake_case
    RenameColumns = Table.RenameColumns(ExpandTotals, {
        {"EventId", "event_id"}, {"InvoiceNumber", "invoice_no"},
        {"TransactionType", "transaction_type"}, {"TransactionStatus", "transaction_status"},
        {"TransactionDatetime", "transaction_datetime"},
        {"StoreNumber", "store_no"}, {"StoreName", "store_name"}, {"StoreType", "store_type"},
        {"CustomerId", "customer_id"}, {"CustomerType", "customer_type"},
        {"TransactionCurrency", "transaction_currency"}, {"BaseCurrency", "base_currency"},
        {"ExchangeRate", "exchange_rate"},
        {"GrossAmount", "gross_amount"}, {"TotalDiscount", "total_discount"},
        {"NetBeforeTax", "net_before_tax"}, {"TaxAmount", "tax_amount"},
        {"FinalPayable", "final_payable"}
    }),

    // Step 8: Add audit columns
    AddIngestionTs = Table.AddColumn(RenameColumns, "ingestion_timestamp",
        each DateTimeZone.UtcNow(), type datetimezone),
    AddBatchId = Table.AddColumn(AddIngestionTs, "batch_id",
        each "BATCH-001", type text),
    AddRecordHash = Table.AddColumn(AddBatchId, "record_hash",
        each Text.Combine({[invoice_no], [store_no], Text.From([transaction_datetime])}, "|"), type text),

    // Step 9: Validate records
    AddValidation = Table.AddColumn(AddRecordHash, "is_valid_record", each
        [invoice_no] <> null and [invoice_no] <> "" and
        [transaction_status] <> null and
        List.Contains({"COMPLETED", "PENDING", "CANCELLED", "REFUNDED"}, [transaction_status]) and
        [store_no] <> null and
        [exchange_rate] <> null, type logical),

    // Step 10: Type conversions
    ChangeTypes = Table.TransformColumnTypes(AddValidation, {
        {"transaction_datetime", type datetime},
        {"exchange_rate", type number},
        {"gross_amount", Currency.Type},
        {"total_discount", Currency.Type},
        {"net_before_tax", Currency.Type},
        {"tax_amount", Currency.Type},
        {"final_payable", Currency.Type}
    })
in
    ChangeTypes
"""

MOCK_PIPELINE_JSON = json.dumps(
    {
        "name": "PL_Bronze_To_Silver_Orchestrator",
        "properties": {
            "activities": [
                {
                    "name": "Generate Batch ID",
                    "type": "SetVariable",
                    "typeProperties": {
                        "variableName": "BatchId",
                        "value": "@concat('BATCH-', formatDateTime(utcnow(), 'yyyyMMdd-HHmmss'))",
                    },
                },
                {
                    "name": "Get Last Watermark",
                    "type": "Lookup",
                    "dependsOn": [{"activity": "Generate Batch ID", "dependencyConditions": ["Succeeded"]}],
                    "typeProperties": {
                        "source": {
                            "type": "SqlDWSource",
                            "sqlReaderQuery": "SELECT MAX(last_processed_timestamp) as last_watermark FROM silver_etl_watermark WHERE table_name = 'silver_transactions' AND status = 'SUCCESS'",
                        }
                    },
                },
                {
                    "name": "DF_Transactions",
                    "type": "ExecuteDataflow",
                    "dependsOn": [{"activity": "Get Last Watermark", "dependencyConditions": ["Succeeded"]}],
                    "typeProperties": {
                        "dataflow": {"referenceName": "DF_Bronze_To_Silver_Transactions"},
                        "parameters": {
                            "WorkspaceId": {"value": "@pipeline().parameters.WorkspaceId"},
                            "LakehouseId": {"value": "@pipeline().parameters.LakehouseId"},
                            "BatchId": {"value": "@variables('BatchId')"},
                        },
                    },
                    "policy": {"timeout": "02:00:00", "retry": 2, "retryIntervalInSeconds": 30},
                },
                {
                    "name": "DF_Customers",
                    "type": "ExecuteDataflow",
                    "dependsOn": [{"activity": "Get Last Watermark", "dependencyConditions": ["Succeeded"]}],
                    "typeProperties": {
                        "dataflow": {"referenceName": "DF_Bronze_To_Silver_Customers"},
                    },
                    "policy": {"timeout": "02:00:00"},
                },
                {
                    "name": "DF_LineItems",
                    "type": "ExecuteDataflow",
                    "dependsOn": [{"activity": "DF_Transactions", "dependencyConditions": ["Succeeded"]}],
                    "typeProperties": {
                        "dataflow": {"referenceName": "DF_Bronze_To_Silver_LineItems"},
                    },
                    "policy": {"timeout": "02:00:00"},
                },
                {
                    "name": "Update Watermark",
                    "type": "Script",
                    "dependsOn": [
                        {"activity": "DF_Transactions", "dependencyConditions": ["Succeeded"]},
                        {"activity": "DF_Customers", "dependencyConditions": ["Succeeded"]},
                        {"activity": "DF_LineItems", "dependencyConditions": ["Succeeded"]},
                    ],
                    "typeProperties": {
                        "scripts": [
                            {
                                "type": "Query",
                                "text": "MERGE silver_etl_watermark AS target USING (SELECT 'silver_transactions' as table_name, GETUTCDATE() as ts) AS source ON target.table_name = source.table_name WHEN MATCHED THEN UPDATE SET last_processed_timestamp = source.ts, status = 'SUCCESS' WHEN NOT MATCHED THEN INSERT (table_name, last_processed_timestamp, status) VALUES (source.table_name, source.ts, 'SUCCESS');",
                            }
                        ]
                    },
                },
            ],
            "parameters": {
                "WorkspaceId": {"type": "string"},
                "LakehouseId": {"type": "string"},
                "EnableIncremental": {"type": "bool", "defaultValue": True},
            },
            "variables": {
                "BatchId": {"type": "String"},
                "PipelineStatus": {"type": "String", "defaultValue": "RUNNING"},
            },
            "annotations": ["BronzeToSilver", "Orchestrator", "ETL"],
        },
    },
    indent=2,
)
