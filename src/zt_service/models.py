"""Strict Pydantic v2 request models for the versioned task contract."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Effort = Literal["XS", "S", "M", "L", "XL", "TBD"]
Status = Literal["Now", "Next", "Backburner", "Done"]
Priority = Literal["P1", "P2", "P3"]
Identifier = Annotated[str, Field(min_length=1)]


class Source(BaseModel):
    """A labeled absolute or register-relative reference attached to a task."""

    model_config = ConfigDict(extra="forbid", strict=True)
    label: str
    href: str


class TaskFields(BaseModel):
    """Shared editable fields and content validation for task requests."""

    model_config = ConfigDict(extra="forbid", strict=True)
    title: str
    description: str
    loe: Effort
    status: Status = "Next"
    priority: Priority | None = None
    notes: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    dependencies: list[Identifier] = Field(default_factory=list)

    @field_validator("title", "description")
    @classmethod
    def nonblank(cls, value: str) -> str:
        """Reject empty or whitespace-only task text without changing its spelling."""
        if not value.strip():
            raise ValueError("Task text must contain non-whitespace characters")
        return value

    @field_validator("title")
    @classmethod
    def single_line(cls, value: str) -> str:
        """Keep task titles to one terminal-safe logical line."""
        if "\r" in value or "\n" in value:
            raise ValueError("Title must be a single line")
        return value

    @field_validator("dependencies")
    @classmethod
    def distinct_dependencies(cls, value: list[str]) -> list[str]:
        """Reject duplicate dependency identifiers before changing the database."""
        if len(value) != len(set(value)):
            raise ValueError("Dependencies must be distinct")
        return value


class CreateTask(TaskFields):
    """Fields accepted when allocating a task ID in an existing project."""

    project_id: Identifier
    status: Literal["Now", "Next"] = "Next"


class PatchTask(TaskFields):
    """A nonempty partial update; only priority may explicitly be null."""

    title: str = ""
    description: str = ""
    loe: Effort = "TBD"

    @model_validator(mode="before")
    @classmethod
    def nonempty(cls, value: Any) -> Any:
        """Require at least one explicit field rather than a default-only patch."""
        if not isinstance(value, dict) or not value:
            raise ValueError("Supply at least one field")
        return value
