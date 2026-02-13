"""
Code Analysis MCP Tools

Exposes code analysis operations as MCP tools:
- parse_dataflow_m_code: Parse Power Query M code structure
- parse_pipeline_json: Parse pipeline definition structure
- analyze_transformation: Analyze code for potential issues
- identify_issue_in_code: Given error + code, locate the issue
"""

import json
from typing import Optional, Dict, List, Any
from ..clients.code_parser import MCodeParser, PipelineParser, identify_code_type


_m_parser = MCodeParser()
_pipeline_parser = PipelineParser()


async def parse_dataflow_m_code(m_code: str) -> Dict[str, Any]:
    """
    Parse Power Query M code to extract structure and transformations.

    Args:
        m_code: Raw M code string from a dataflow definition

    Returns:
        Dictionary containing:
        - steps: List of named steps with operation types
        - source_tables: Tables referenced as data sources
        - output_columns: Column names in the output
        - transformations: Type conversions, computed columns
        - validations: Validation rules found in code
    """
    return _m_parser.parse(m_code)


async def parse_pipeline_json(pipeline_json: str) -> Dict[str, Any]:
    """
    Parse ADF/Fabric pipeline JSON definition.

    Args:
        pipeline_json: JSON string of pipeline definition

    Returns:
        Dictionary containing:
        - name: Pipeline name
        - activities: List of activities with types, dependencies, policies
        - parameters: Pipeline parameters
        - variables: Pipeline variables
        - dependency_graph: Activity dependency graph
        - dataflow_references: Referenced dataflows
    """
    return _pipeline_parser.parse(pipeline_json)


async def analyze_transformation(
    code_snippet: str,
    code_type: str = "auto",
) -> Dict[str, Any]:
    """
    Analyze a code snippet for potential issues and best practices.

    Args:
        code_snippet: Code to analyze
        code_type: "m_code", "pipeline_json", "sql", or "auto" to detect

    Returns:
        Dictionary with operation_type, potential_issues, and best_practices.
    """
    if code_type == "auto":
        code_type = identify_code_type(code_snippet)

    result = {
        "code_type": code_type,
        "potential_issues": [],
        "best_practices": [],
        "referenced_objects": [],
    }

    if code_type == "m_code":
        parsed = _m_parser.parse(code_snippet)
        result["parsed_structure"] = parsed

        # Check for common M code issues
        if any("exchange_rate" in str(t) for t in parsed.get("transformations", [])):
            if not any("null" in str(v).lower() for v in parsed.get("validations", [])):
                result["potential_issues"].append(
                    "exchange_rate is used in type conversion but no null check found - "
                    "null values will cause conversion errors"
                )

        # Check for null handling in validations
        for val in parsed.get("validations", []):
            if val.get("operator") == "<>" and val.get("value") == "null":
                result["best_practices"].append(
                    f"Good: Null check on column '{val.get('column')}' before processing"
                )

        # Check for type conversions without null handling
        type_cols = [t["column"] for t in parsed.get("transformations", []) if t["type"] == "type_conversion"]
        validated_cols = [v["column"] for v in parsed.get("validations", [])]
        for col in type_cols:
            if col not in validated_cols:
                result["potential_issues"].append(
                    f"Column '{col}' has type conversion but no validation - "
                    "null/invalid values may cause runtime errors"
                )

        result["referenced_objects"] = parsed.get("source_tables", [])

    elif code_type == "pipeline_json":
        parsed = _pipeline_parser.parse(code_snippet)
        result["parsed_structure"] = parsed

        # Check for missing retry policies
        for act in parsed.get("activities", []):
            if act.get("type") == "ExecuteDataflow":
                policy = act.get("policy")
                if not policy or policy.get("retry", 0) == 0:
                    result["potential_issues"].append(
                        f"Activity '{act['name']}' has no retry policy - "
                        "transient failures will not be retried"
                    )
                if not policy or not policy.get("timeout"):
                    result["potential_issues"].append(
                        f"Activity '{act['name']}' has no timeout - "
                        "long-running dataflows could run indefinitely"
                    )

        # Check for failure handling
        activities_with_failure_deps = set()
        for act in parsed.get("activities", []):
            for dep_act, conditions in act.get("dependency_conditions", {}).items():
                if "Failed" in conditions:
                    activities_with_failure_deps.add(dep_act)

        dataflow_activities = [a["name"] for a in parsed.get("activities", []) if a.get("type") == "ExecuteDataflow"]
        for df_act in dataflow_activities:
            if df_act not in activities_with_failure_deps:
                result["best_practices"].append(
                    f"Consider adding failure handling for activity '{df_act}'"
                )

        result["referenced_objects"] = parsed.get("dataflow_references", [])

    return result


async def identify_issue_in_code(
    code_content: str,
    error_message: str,
    data_context: Optional[Dict] = None,
) -> Dict[str, Any]:
    """
    Given code and an error, identify the likely issue location.

    Args:
        code_content: Full code content to analyze
        error_message: Error message or description
        data_context: Optional data examples showing the issue

    Returns:
        Dictionary with likely_issue_location, root_cause_analysis,
        suggested_fix, and confidence score.
    """
    code_type = identify_code_type(code_content)
    error_lower = error_message.lower()

    result = {
        "code_type": code_type,
        "likely_issue_location": None,
        "root_cause_analysis": "",
        "suggested_fix": "",
        "confidence": 0.0,
    }

    if code_type == "m_code":
        parsed = _m_parser.parse(code_content)

        # NULL-related errors
        if "null" in error_lower or "cannot be converted" in error_lower:
            # Find type conversion steps
            type_steps = [
                s for s in parsed.get("steps", [])
                if s.get("operation") == "type_conversion"
            ]
            if type_steps:
                result["likely_issue_location"] = {
                    "step_name": type_steps[0]["step_name"],
                    "operation": "type_conversion",
                    "expression": type_steps[0].get("expression_preview", ""),
                }
                # Check which column
                col_match = _find_problem_column(error_message, parsed)
                result["root_cause_analysis"] = (
                    f"The type conversion step '{type_steps[0]['step_name']}' is failing because "
                    f"column '{col_match}' contains null or invalid values that cannot be "
                    f"converted to the target type. The validation step checks for nulls but "
                    f"invalid records may still reach the type conversion step if they are not "
                    f"filtered out."
                )
                result["suggested_fix"] = (
                    f"Add a Table.SelectRows step BEFORE the type conversion to filter out "
                    f"records where is_valid_record = false:\n\n"
                    f'    FilterValid = Table.SelectRows(AddValidation, each [is_valid_record] = true),\n\n'
                    f"Then change the ChangeTypes step to reference FilterValid instead of AddValidation."
                )
                result["confidence"] = 0.85

                if data_context:
                    result["data_evidence"] = _find_data_evidence(data_context, col_match)

        # Missing column errors
        elif "column" in error_lower and ("not found" in error_lower or "missing" in error_lower):
            expand_steps = [
                s for s in parsed.get("steps", [])
                if s.get("operation") in ("expand_record", "expand_table")
            ]
            if expand_steps:
                result["likely_issue_location"] = {
                    "step_name": expand_steps[-1]["step_name"],
                    "operation": expand_steps[-1]["operation"],
                }
                result["root_cause_analysis"] = (
                    "A column referenced in a later step is not being extracted "
                    "during the expand step. This can happen when the source JSON "
                    "schema changes or a field is optional."
                )
                result["suggested_fix"] = (
                    "Add the missing column to the ExpandRecordColumn field list, "
                    "or add a null check after expansion."
                )
                result["confidence"] = 0.7

        # Row count mismatch
        elif "mismatch" in error_lower or "count" in error_lower:
            filter_steps = [
                s for s in parsed.get("steps", [])
                if s.get("operation") == "filter"
            ]
            result["root_cause_analysis"] = (
                "Row count mismatches between layers are typically caused by: "
                "1) Records filtered out by validation logic, "
                "2) NULL key values dropped during joins, "
                "3) Deduplication removing legitimate records."
            )
            if filter_steps:
                result["likely_issue_location"] = {
                    "step_name": filter_steps[0]["step_name"],
                    "operation": "filter",
                }
            result["suggested_fix"] = (
                "Check the quarantine table for records that failed validation. "
                "Also verify that the gold layer join keys (sku, customer_id, store_no) "
                "don't have null values being silently dropped."
            )
            result["confidence"] = 0.6

    elif code_type == "pipeline_json":
        parsed = _pipeline_parser.parse(code_content)

        if "timeout" in error_lower:
            long_activities = [
                a for a in parsed.get("activities", [])
                if a.get("policy") and a["policy"].get("timeout")
            ]
            if long_activities:
                result["likely_issue_location"] = {
                    "activity_name": long_activities[0]["name"],
                    "type": long_activities[0]["type"],
                }
                result["root_cause_analysis"] = (
                    f"Activity '{long_activities[0]['name']}' timed out. "
                    "This could be due to large data volume or slow source."
                )
                result["suggested_fix"] = "Increase timeout or implement incremental loading."
                result["confidence"] = 0.75

    return result


def _find_problem_column(error_msg: str, parsed: Dict) -> str:
    """Try to identify the problem column from error message."""
    # Look for column name in error
    for col_ref in ["exchange_rate", "gross_amount", "net_before_tax", "tax_amount", "final_payable"]:
        if col_ref in error_msg.lower():
            return col_ref
    # Default to first type-converted column
    for t in parsed.get("transformations", []):
        if t.get("type") == "type_conversion":
            return t.get("column", "unknown")
    return "unknown"


def _find_data_evidence(data_context: Dict, column: str) -> List[Dict]:
    """Find data records that demonstrate the issue."""
    evidence = []
    for table, data in data_context.items():
        rows = data if isinstance(data, list) else data.get("sample_data", [])
        for row in rows:
            if column in row and (row[column] is None or row[column] == ""):
                evidence.append({"table": table, "record": row, "issue_column": column})
    return evidence[:5]
