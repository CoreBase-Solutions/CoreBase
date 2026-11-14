"""Closed requests, explicit concurrency versions and stable response types."""

from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(Closed):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    owner_user_id: UUID | None = None
    customer_party_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value.strip()


class ProjectUpdate(Closed):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    status: Literal["active", "on_hold", "completed"] | None = None
    owner_user_id: UUID | None = None
    customer_party_id: UUID | None = None

    @field_validator("name", "description", "status", mode="before")
    @classmethod
    def not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be null")
        return value

    @field_validator("name")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name cannot be blank")
        return value.strip()

    @model_validator(mode="after")
    def meaningful_patch(self) -> Self:
        if self.model_fields_set == {"version"}:
            raise ValueError("Choose a field to update")
        return self


class ProjectOut(ProjectCreate):
    id: UUID
    status: Literal["active", "on_hold", "completed"]
    version: int
    created_at: datetime
    updated_at: datetime


class TaskCreate(Closed):
    project_id: UUID
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=5000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    assignee_user_id: UUID | None = None
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Title must not be blank")
        return value.strip()


class TaskUpdate(Closed):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    status: Literal["todo", "in_progress", "done"] | None = None
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    assignee_user_id: UUID | None = None
    due_date: date | None = None

    @field_validator("title", "description", "status", "priority", mode="before")
    @classmethod
    def nonnullable_fields(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be null")
        return value

    @model_validator(mode="after")
    def meaningful_patch(self) -> Self:
        if self.model_fields_set == {"version"}:
            raise ValueError("Choose a field to update")
        return self


class TaskOut(TaskCreate):
    id: UUID
    status: Literal["todo", "in_progress", "done"]
    version: int
    created_at: datetime
    updated_at: datetime


class CommentCreate(Closed):
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("body")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Comment must not be blank")
        return value.strip()


class CommentOut(Closed):
    id: UUID
    task_id: UUID
    author_user_id: UUID
    author_name: str
    body: str
    created_at: datetime


class LinkCreate(Closed):
    kind: Literal["deal", "ticket"]
    reference_id: UUID
