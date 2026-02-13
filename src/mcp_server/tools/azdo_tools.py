"""
Azure DevOps MCP Tools

Exposes Azure DevOps operations as MCP tools:
- get_code_file: Retrieve file content from repo
- get_work_item: Retrieve work item details
- search_code: Search code in repository
- get_recent_commits: Get commit history
- get_pipeline_runs: Get pipeline execution history
"""

from typing import Optional, List, Dict, Any
from ..clients.azdo_client import AzureDevOpsClient


async def get_code_file(
    client: AzureDevOpsClient,
    file_path: str,
    branch: str = "main",
) -> Dict[str, Any]:
    """
    Get a specific file from Azure DevOps repository.

    Args:
        client: AzureDevOps client instance
        file_path: Path to file in the repo
        branch: Branch name (default: main)

    Returns:
        Dictionary with file_path, content, type, and last_commit info.
    """
    return await client.get_file_content(file_path, branch)


async def get_work_item(
    client: AzureDevOpsClient,
    work_item_id: int,
) -> Dict[str, Any]:
    """
    Get Azure DevOps work item (bug, task, user story) with full details.

    Args:
        client: AzureDevOps client instance
        work_item_id: Work item ID number

    Returns:
        Work item with fields, description, state, assignee, and relations.
    """
    raw = await client.get_work_item(work_item_id)
    fields = raw.get("fields", {})
    return {
        "id": raw.get("id", work_item_id),
        "type": fields.get("System.WorkItemType", "Unknown"),
        "title": fields.get("System.Title", ""),
        "description": fields.get("System.Description", ""),
        "state": fields.get("System.State", ""),
        "assigned_to": fields.get("System.AssignedTo", {}).get("displayName", "Unassigned"),
        "tags": fields.get("System.Tags", "").split("; ") if fields.get("System.Tags") else [],
        "priority": fields.get("Microsoft.VSTS.Common.Priority", 0),
        "created_date": fields.get("System.CreatedDate", ""),
        "related_commits": [
            r for r in raw.get("relations", [])
            if r.get("rel") == "ArtifactLink"
        ],
    }


async def search_code(
    client: AzureDevOpsClient,
    search_query: str,
    file_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search code in Azure DevOps repository.

    Args:
        client: AzureDevOps client instance
        search_query: Text or pattern to search for
        file_filter: Optional file extension filter (e.g., "*.pq")

    Returns:
        List of matches with file_path, line_number, context, and match.
    """
    return await client.search_code(search_query, file_filter)


async def get_recent_commits(
    client: AzureDevOpsClient,
    file_path: Optional[str] = None,
    top: int = 20,
) -> List[Dict[str, Any]]:
    """
    Get recent commits, optionally filtered by file path.

    Args:
        client: AzureDevOps client instance
        file_path: Optional file path to filter commits
        top: Maximum number of commits to return

    Returns:
        List of commits with id, author, date, message, and change counts.
    """
    return await client.get_recent_commits(file_path, top)


async def get_pipeline_runs(
    client: AzureDevOpsClient,
    pipeline_name: Optional[str] = None,
    status: Optional[str] = None,
    top: int = 20,
) -> List[Dict[str, Any]]:
    """
    Get pipeline run history with status and errors.

    Args:
        client: AzureDevOps client instance
        pipeline_name: Optional pipeline name filter
        status: Optional status filter (Succeeded, Failed, Cancelled)
        top: Maximum runs to return

    Returns:
        List of pipeline runs with status, duration, and error details.
    """
    return await client.get_pipeline_runs(pipeline_name, status, top)
