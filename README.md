# Pipeline Debug Agent (AI Use Case 1)

AI Agent that debugs Fabric/ADF data pipelines by combining **Azure DevOps**, **Fabric Database**, and **Code Analysis** through MCP (Model Context Protocol).

## What It Does

| Use Case | Description |
|----------|-------------|
| Code + Data Questions | Select code, ask questions, get sample data from database |
| Issue Location | Pinpoint where in code an issue occurs with specific data evidence |
| Work Item Analysis | Fetch bug/task from Azure DevOps, cross-reference code and DB to find root cause |
| Fix Suggestion | Provide concrete before/after code changes |

## Architecture

```
User (VSCode) --> Debug Agent (LangGraph) --> MCP Server (FastMCP)
                       |                          |
                  4-Node Workflow         17 MCP Tools
                  [Understand]           [Azure DevOps: 5]
                  [Analyze]              [Fabric DB: 6]
                  [Diagnose]             [Code Analysis: 4]
                  [Synthesize]           [Schema: 2]
```

## Target Environment

- **Azure DevOps Repo:** `fabric-adf-gen2-project`
- **Fabric Workspace:** `adf-workspace`
- **Silver Layer:** 14 tables (transactions, customers, stores, line_items, etc.)
- **Gold Layer:** 7 dimensions + 5 facts (DimCustomer, FactSalesLine, etc.)

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your Azure DevOps PAT, Fabric connection, and LLM keys
```

### 3. Run MCP Server

```bash
python -m src.mcp_server.server
```

### 4. Use the Agent

```python
from src.agent.debug_agent import create_agent

agent = create_agent()

# Simple query
response = agent.query_sync("Why did the bronze-to-silver pipeline fail yesterday?")

# With code selection
response = agent.query_sync(
    "Show me sample data that fails this validation",
    code_selection='[exchange_rate] <> null',
    code_file_path="definitions/dataflows/.../mashup.pq"
)

# With work item
response = agent.query_sync(
    "Find the root cause of this bug",
    work_item_id=101
)
```

## Mock Mode

Set `DEBUG_MOCK_MODE=true` in `.env` to run without real Azure DevOps or Fabric connections. All tools return realistic sample data for development and testing.

## MCP Tools (17)

### Azure DevOps (5)
- `get_code_file` - Get file from repo
- `get_work_item` - Get bug/task details
- `search_code` - Search code in repo
- `get_recent_commits` - Get commit history
- `get_pipeline_runs` - Get pipeline run history

### Fabric Database (6)
- `get_sample_data` - Get sample rows from tables
- `get_data_for_code_context` - Get data based on code snippet
- `run_validation_query` - Run null/duplicate/FK checks
- `compare_layers` - Reconcile silver vs gold
- `get_quarantine_records` - Get failed records
- `get_etl_watermark_status` - Get ETL checkpoint status

### Code Analysis (4)
- `parse_dataflow_m_code` - Parse Power Query M code
- `parse_pipeline_json` - Parse pipeline definition
- `analyze_transformation` - Analyze code for issues
- `identify_issue_in_code` - Locate issue from error message

### Schema (2)
- `get_table_schema` - Get column definitions
- `get_lineage` - Trace data lineage

## Project Structure

```
AI_USECASE_1/
├── config/settings.py           # Configuration dataclasses
├── src/
│   ├── mcp_server/
│   │   ├── server.py            # FastMCP entry point
│   │   ├── tools/               # 4 tool modules
│   │   └── clients/             # AzDO, Fabric, CodeParser
│   └── agent/
│       ├── debug_agent.py       # LangGraph 4-node workflow
│       ├── mcp_client.py        # Tool registry + mock
│       └── prompts.py           # System prompts
├── mock_data/                   # Sample test data
├── notebooks/                   # Design docs
├── requirements.txt
└── .env.example
```
