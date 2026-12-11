"""Typed schemas shared by the MCP server tools (become the tools' JSON input/output schemas)."""
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

Priority = Literal["low", "medium", "high"]
Status = Literal["todo", "in_progress", "done"]
DateStr = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="Date as YYYY-MM-DD")]
Title = Annotated[str, Field(min_length=1, max_length=200)]


class Task(BaseModel):
    id: int
    title: str
    description: str
    due_date: Optional[str]
    priority: Priority
    status: Status