"""MCP Task-Manager server (official `mcp` SDK, FastMCP, stdio transport, SQLite)."""
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

import database as db
from models import DateStr, Priority, Status, Task, Title

mcp = FastMCP("task-manager")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
def create_task(
    title: Title,
    description: str = "",
    due_date: Optional[DateStr] = None,
    priority: Priority = "medium",
) -> Task:
    """Create a new task. Returns the created task."""
    return Task(**db.create_task(title, description, due_date, priority))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_tasks(
    status: Optional[Status] = None,
    priority: Optional[Priority] = None,
    overdue_only: Annotated[bool, Field(description="Only tasks due before today that are not done")] = False,
    due_on: Optional[DateStr] = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 100,
) -> list[Task]:
    """List tasks, optionally filtered, ordered by due date."""
    return [Task(**r) for r in db.list_tasks(status, priority, overdue_only, due_on, limit)]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True))
def update_task(
    id: int,
    title: Optional[Title] = None,
    description: Optional[str] = None,
    due_date: Optional[DateStr] = None,
    priority: Optional[Priority] = None,
    status: Optional[Status] = None,
) -> Task:
    """Update fields of an existing task by id. Only provided fields change."""
    return Task(**db.update_task(id, title=title, description=description,
                                 due_date=due_date, priority=priority, status=status))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True))
def delete_task(id: int) -> dict:
    """Permanently delete a task by id."""
    return db.delete_task(id)


if __name__ == "__main__":
    mcp.run()