"""SQLModel ORM tables for the APP backend.

Three tables:
  Session   — a chat conversation (title + timestamps)
  Message   — one message inside a session (user / assistant / tool)
  Artifact  — a binary or structured artifact produced/consumed in a session
               (image, mesh, footprint, graph, plan2d, cad_image, model3d …)
               Forms a fork tree via optional self-referencing parent_id.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Column
from sqlalchemy.types import JSON
from sqlmodel import Field, SQLModel


class Session(SQLModel, table=True):
    """A chat conversation."""
    id:         str      = Field(primary_key=True)
    title:      str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Message(SQLModel, table=True):
    """One message inside a session."""
    id:          str           = Field(primary_key=True)
    session_id:  str           = Field(foreign_key="session.id", index=True)
    role:        str           # "user" | "assistant" | "tool"
    content:     str
    tool_name:   Optional[str] = Field(default=None)
    tool_args:   Optional[dict] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    artifact_id: Optional[str] = Field(default=None)
    created_at:  datetime      = Field(default_factory=datetime.utcnow)


class Artifact(SQLModel, table=True):
    """A binary or structured artifact produced or consumed in a session.

    type enum (open):
        image | mesh | footprint | typology | graph | plan2d | cad_image | model3d

    source enum:
        uploaded | generated | cached

    Fork tree: parent_id is a self-referencing FK so alternative layouts / edits
    form a tree rooted at the original artifact.
    """
    id:           str           = Field(primary_key=True)
    session_id:   str           = Field(foreign_key="session.id", index=True)
    type:         str
    parent_id:    Optional[str] = Field(default=None, foreign_key="artifact.id")
    branch_label: Optional[str] = Field(default=None)
    step:         Optional[str] = Field(default=None)  # pipeline step that produced it
    source:       str           # uploaded | generated | cached
    payload_json: Optional[dict] = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    file_path:    Optional[str] = Field(default=None)  # relative to DATA_DIR, served via /files
    file_hash:    Optional[str] = Field(default=None)  # sha256 hex
    mime:         Optional[str] = Field(default=None)
    created_at:   datetime      = Field(default_factory=datetime.utcnow)
