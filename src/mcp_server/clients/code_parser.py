"""
Code Parser for Dataflow M Code and Pipeline JSON

Parses Power Query (M language) and ADF/Fabric pipeline definitions
to extract structure, transformations, and dependencies.
"""

import re
import json
import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)


class MCodeParser:
    """
    Parser for Power Query M language used in Fabric Dataflow Gen2.

    Extracts:
    - Query steps with operation types
    - Source/destination tables
    - Column references and transformations
    - Validation logic
    """

    def parse(self, m_code: str) -> Dict[str, Any]:
        """Parse M code and return structured representation."""
        try:
            steps = self._extract_steps(m_code)
            source_tables = self._extract_source_tables(m_code)
            columns = self._extract_columns(m_code)
            transformations = self._extract_transformations(m_code)
            validations = self._extract_validations(m_code)

            return {
                "steps": steps,
                "source_tables": source_tables,
                "output_columns": columns,
                "transformations": transformations,
                "validations": validations,
                "step_count": len(steps),
            }
        except Exception as e:
            logger.error(f"M code parse error: {e}")
            return {"error": str(e), "steps": [], "source_tables": [], "output_columns": []}

    def _extract_steps(self, m_code: str) -> List[Dict[str, Any]]:
        """Extract named steps from let...in expression."""
        steps = []
        # Match: StepName = <expression>,
        pattern = r"^\s*(\w+)\s*=\s*(.+?)(?:,\s*$|$)"
        for match in re.finditer(pattern, m_code, re.MULTILINE):
            step_name = match.group(1).strip()
            expression = match.group(2).strip()
            operation = self._identify_operation(expression)
            steps.append({
                "step_name": step_name,
                "operation": operation,
                "expression_preview": expression[:120] + ("..." if len(expression) > 120 else ""),
            })
        return steps

    def _identify_operation(self, expression: str) -> str:
        """Identify the M function/operation type."""
        operations = [
            ("Table.SelectRows", "filter"),
            ("Table.ExpandRecordColumn", "expand_record"),
            ("Table.ExpandTableColumn", "expand_table"),
            ("Table.RenameColumns", "rename"),
            ("Table.TransformColumnTypes", "type_conversion"),
            ("Table.AddColumn", "add_column"),
            ("Table.RemoveColumns", "remove_columns"),
            ("Table.Group", "group_by"),
            ("Table.Sort", "sort"),
            ("Table.Distinct", "deduplicate"),
            ("Table.Join", "join"),
            ("Lakehouse.Contents", "lakehouse_source"),
            ("Json.Document", "json_parse"),
            ("Text.Combine", "text_combine"),
            ("List.Contains", "list_contains"),
        ]
        for func, op_type in operations:
            if func in expression:
                return op_type
        return "other"

    def _extract_source_tables(self, m_code: str) -> List[str]:
        """Extract source table references."""
        tables = []
        # Look for Lakehouse path references
        lakehouse_pattern = r'\[Id\s*=\s*"([^"]+)"\]'
        for match in re.finditer(lakehouse_pattern, m_code):
            tables.append(match.group(1))
        # Look for explicit table names
        table_pattern = r'(?:silver_|gold\.|bronze/)\w+'
        for match in re.finditer(table_pattern, m_code):
            tables.append(match.group(0))
        return list(set(tables))

    def _extract_columns(self, m_code: str) -> List[str]:
        """Extract column names from rename/select operations."""
        columns = []
        # Extract from RenameColumns: {"OldName", "new_name"}
        rename_pattern = r'\{"(\w+)",\s*"(\w+)"\}'
        for match in re.finditer(rename_pattern, m_code):
            columns.append(match.group(2))  # Use the new name
        # Extract from ExpandRecordColumn field lists
        expand_pattern = r'ExpandRecordColumn\([^,]+,\s*"[^"]+",\s*\{([^}]+)\}'
        for match in re.finditer(expand_pattern, m_code):
            fields = re.findall(r'"(\w+)"', match.group(1))
            columns.extend(fields)
        return list(set(columns))

    def _extract_transformations(self, m_code: str) -> List[Dict[str, str]]:
        """Extract transformation operations with details."""
        transforms = []
        # Type conversions
        type_pattern = r'\{"(\w+)",\s*(type\s+\w+|Currency\.Type)\}'
        for match in re.finditer(type_pattern, m_code):
            transforms.append({
                "type": "type_conversion",
                "column": match.group(1),
                "target_type": match.group(2),
            })
        # AddColumn expressions
        add_col_pattern = r'Table\.AddColumn\([^,]+,\s*"(\w+)",\s*each\s+(.+?)(?:,\s*type|\))'
        for match in re.finditer(add_col_pattern, m_code, re.DOTALL):
            transforms.append({
                "type": "computed_column",
                "column": match.group(1),
                "expression": match.group(2).strip()[:200],
            })
        return transforms

    def _extract_validations(self, m_code: str) -> List[Dict[str, str]]:
        """Extract validation logic from AddColumn steps."""
        validations = []
        # Look for is_valid patterns
        valid_pattern = r'is_valid\w*",\s*each\s*\n?\s*(.+?)(?:,\s*type\s+logical)'
        for match in re.finditer(valid_pattern, m_code, re.DOTALL):
            expr = match.group(1).strip()
            # Extract individual conditions
            conditions = re.findall(r'\[(\w+)\]\s*(<>|=|>|<)\s*(\S+)', expr)
            for col, op, val in conditions:
                validations.append({"column": col, "operator": op, "value": val, "raw_expression": expr[:200]})
        return validations


class PipelineParser:
    """
    Parser for ADF/Fabric pipeline JSON definitions.

    Extracts:
    - Activities with types and dependencies
    - Parameters and variables
    - Dataflow references
    - Error handling and retry policies
    """

    def parse(self, pipeline_json: str) -> Dict[str, Any]:
        """Parse pipeline JSON and return structured representation."""
        try:
            if isinstance(pipeline_json, str):
                data = json.loads(pipeline_json)
            else:
                data = pipeline_json

            props = data.get("properties", data)
            activities = self._extract_activities(props.get("activities", []))
            parameters = props.get("parameters", {})
            variables = props.get("variables", {})
            annotations = props.get("annotations", [])

            return {
                "name": data.get("name", "unknown"),
                "activities": activities,
                "activity_count": len(activities),
                "parameters": parameters,
                "variables": variables,
                "annotations": annotations,
                "dependency_graph": self._build_dependency_graph(activities),
                "dataflow_references": self._extract_dataflow_refs(activities),
            }
        except Exception as e:
            logger.error(f"Pipeline parse error: {e}")
            return {"error": str(e), "activities": []}

    def _extract_activities(self, activities: List[Dict]) -> List[Dict[str, Any]]:
        """Extract activity details."""
        result = []
        for act in activities:
            deps = [d.get("activity") for d in act.get("dependsOn", [])]
            dep_conditions = {
                d.get("activity"): d.get("dependencyConditions", [])
                for d in act.get("dependsOn", [])
            }
            policy = act.get("policy", {})
            type_props = act.get("typeProperties", {})

            activity = {
                "name": act.get("name"),
                "type": act.get("type"),
                "depends_on": deps,
                "dependency_conditions": dep_conditions,
                "policy": {
                    "timeout": policy.get("timeout"),
                    "retry": policy.get("retry", 0),
                    "retry_interval": policy.get("retryIntervalInSeconds"),
                } if policy else None,
            }

            # Extract dataflow reference if applicable
            if act.get("type") == "ExecuteDataflow":
                df_ref = type_props.get("dataflow", {}).get("referenceName")
                activity["dataflow_reference"] = df_ref

            # Extract script content if applicable
            if act.get("type") == "Script":
                scripts = type_props.get("scripts", [])
                activity["scripts"] = [s.get("text", "")[:200] for s in scripts]

            result.append(activity)
        return result

    def _build_dependency_graph(self, activities: List[Dict]) -> Dict[str, List[str]]:
        """Build activity dependency graph."""
        graph = {}
        for act in activities:
            name = act.get("name", "unknown")
            graph[name] = act.get("depends_on", [])
        return graph

    def _extract_dataflow_refs(self, activities: List[Dict]) -> List[str]:
        """Extract all dataflow references from activities."""
        refs = []
        for act in activities:
            ref = act.get("dataflow_reference")
            if ref:
                refs.append(ref)
        return refs


def identify_code_type(content: str) -> str:
    """Identify the type of code content."""
    content_stripped = content.strip()
    if content_stripped.startswith("let") and "in\n" in content_stripped:
        return "m_code"
    try:
        data = json.loads(content_stripped)
        if "properties" in data and "activities" in data.get("properties", {}):
            return "pipeline_json"
        if "document" in data or "queries" in data:
            return "dataflow_json"
        return "json"
    except (json.JSONDecodeError, TypeError):
        pass
    if "SELECT " in content.upper() or "CREATE TABLE" in content.upper():
        return "sql"
    return "unknown"
