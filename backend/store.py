"""Data-access layer — DB init + CRUD + blob persistence.

All tracks call functions from this module; they never access the DB engine or
session directly. Returns ORM objects so FastAPI can serialize them via the
model's schema.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import event, text
from sqlmodel import Session as DBSession, SQLModel, create_engine, select

import app_config
from models import Artifact, Message, Session


# ── Engine (singleton) ────────────────────────────────────────────────────────
_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        app_config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(
            f"sqlite:///{app_config.DB_PATH}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(_engine, "connect")
        def _set_wal(dbapi_conn, _conn_record):
            dbapi_conn.execute("PRAGMA journal_mode=WAL")

    return _engine


# ── Initialisation ────────────────────────────────────────────────────────────

def init_db() -> None:
    """Create all tables. Call once at app startup."""
    engine = _get_engine()
    SQLModel.metadata.create_all(engine)


# ── Session CRUD ──────────────────────────────────────────────────────────────

def create_session(title: str) -> Session:
    now = datetime.utcnow()
    sess = Session(id=uuid.uuid4().hex, title=title, created_at=now, updated_at=now)
    with DBSession(_get_engine()) as db:
        db.add(sess)
        db.commit()
        db.refresh(sess)
        return _detach(sess)


def list_sessions() -> list[Session]:
    with DBSession(_get_engine()) as db:
        rows = db.exec(select(Session).order_by(Session.created_at.desc())).all()
        return [_detach(r) for r in rows]


def get_session(id: str) -> Optional[Session]:
    with DBSession(_get_engine()) as db:
        row = db.get(Session, id)
        return _detach(row) if row else None


def touch_session(id: str) -> None:
    """Update updated_at to now."""
    with DBSession(_get_engine()) as db:
        row = db.get(Session, id)
        if row:
            row.updated_at = datetime.utcnow()
            db.add(row)
            db.commit()


def rename_session(id: str, title: str) -> Optional[Session]:
    """Set a session's title. Returns the updated session or None if not found."""
    with DBSession(_get_engine()) as db:
        row = db.get(Session, id)
        if row is None:
            return None
        row.title = title
        row.updated_at = datetime.utcnow()
        db.add(row)
        db.commit()
        db.refresh(row)
        return _detach(row)


def delete_session(id: str) -> bool:
    """Delete a session and cascade its messages, artifacts, and blob files.

    Returns True if the session existed and was deleted.
    """
    with DBSession(_get_engine()) as db:
        row = db.get(Session, id)
        if row is None:
            return False
        for m in db.exec(select(Message).where(Message.session_id == id)).all():
            db.delete(m)
        for a in db.exec(select(Artifact).where(Artifact.session_id == id)).all():
            db.delete(a)
        db.delete(row)
        db.commit()

    # Remove the on-disk blob directory for this session
    import shutil
    blob_dir = app_config.DATA_DIR / "sessions" / id
    if blob_dir.exists():
        shutil.rmtree(blob_dir, ignore_errors=True)
    return True


# ── Message CRUD ──────────────────────────────────────────────────────────────

def add_message(
    session_id: str,
    role: str,
    content: str,
    tool_name: Optional[str] = None,
    tool_args: Optional[dict] = None,
    artifact_id: Optional[str] = None,
) -> Message:
    msg = Message(
        id=uuid.uuid4().hex,
        session_id=session_id,
        role=role,
        content=content,
        tool_name=tool_name,
        tool_args=tool_args,
        artifact_id=artifact_id,
        created_at=datetime.utcnow(),
    )
    with DBSession(_get_engine()) as db:
        db.add(msg)
        db.commit()
        db.refresh(msg)
        return _detach(msg)


def get_messages(session_id: str) -> list[Message]:
    with DBSession(_get_engine()) as db:
        rows = db.exec(
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at)
        ).all()
        return [_detach(r) for r in rows]


# ── Artifact CRUD ─────────────────────────────────────────────────────────────

def create_artifact(
    session_id: str,
    type: str,
    source: str,
    parent_id: Optional[str] = None,
    branch_label: Optional[str] = None,
    step: Optional[str] = None,
    payload: Optional[dict] = None,
    blob_bytes: Optional[bytes] = None,
    ext: Optional[str] = None,
    mime: Optional[str] = None,
) -> Artifact:
    """Create an artifact row, optionally persisting a binary blob to disk.

    If blob_bytes is given:
      - writes to DATA_DIR/sessions/{session_id}/{artifact_id}.{ext}
      - computes sha256 hex → file_hash
      - sets file_path as a relative forward-slash path (served via /files)
    """
    artifact_id = uuid.uuid4().hex
    file_path: Optional[str] = None
    file_hash: Optional[str] = None

    if blob_bytes is not None:
        ext_clean = (ext or "bin").lstrip(".")
        blob_dir  = app_config.DATA_DIR / "sessions" / session_id
        blob_dir.mkdir(parents=True, exist_ok=True)
        blob_file = blob_dir / f"{artifact_id}.{ext_clean}"
        blob_file.write_bytes(blob_bytes)
        file_hash = hashlib.sha256(blob_bytes).hexdigest()
        # Relative path with forward slashes — served at /files/sessions/...
        file_path = f"sessions/{session_id}/{artifact_id}.{ext_clean}"

    artifact = Artifact(
        id=artifact_id,
        session_id=session_id,
        type=type,
        parent_id=parent_id,
        branch_label=branch_label,
        step=step,
        source=source,
        payload_json=payload,
        file_path=file_path,
        file_hash=file_hash,
        mime=mime,
        created_at=datetime.utcnow(),
    )
    with DBSession(_get_engine()) as db:
        db.add(artifact)
        db.commit()
        db.refresh(artifact)
        return _detach(artifact)


def get_artifact(id: str) -> Optional[Artifact]:
    with DBSession(_get_engine()) as db:
        row = db.get(Artifact, id)
        return _detach(row) if row else None


def list_artifacts(session_id: str) -> list[Artifact]:
    with DBSession(_get_engine()) as db:
        rows = db.exec(
            select(Artifact)
            .where(Artifact.session_id == session_id)
            .order_by(Artifact.created_at)
        ).all()
        return [_detach(r) for r in rows]


def get_children(parent_id: str) -> list[Artifact]:
    """All artifacts whose parent_id matches — the fork children."""
    with DBSession(_get_engine()) as db:
        rows = db.exec(
            select(Artifact)
            .where(Artifact.parent_id == parent_id)
            .order_by(Artifact.created_at)
        ).all()
        return [_detach(r) for r in rows]


def list_assets(types: tuple[str, ...] = ("image", "mesh")) -> list[Artifact]:
    """UNIQUE assets (de-duplicated by content hash) of the given types across ALL
    sessions, newest first.

    Powers the cross-session asset library: every image/mesh ever used can be re-attached
    into a new chat, but each DISTINCT file is shown only ONCE — even when the same content
    was generated / uploaded / attached into several sessions. Each genuinely-different
    mesh (a distinct generation has distinct bytes → a distinct hash) still gets its own
    tile; only byte-identical copies (re-uploads, library re-attaches, the shared fallback)
    collapse, which is what keeps the library from filling with duplicates.
    """
    with DBSession(_get_engine()) as db:
        rows = db.exec(
            select(Artifact)
            .where(Artifact.type.in_(types))          # type: ignore[attr-defined]
            .where(Artifact.file_path.is_not(None))   # only assets with a blob
            .order_by(Artifact.created_at.desc())
        ).all()
        seen: set[str] = set()
        uniq: list[Artifact] = []
        for r in rows:
            key = r.file_hash or r.id        # content-address; fall back to id if no hash
            if key in seen:
                continue
            seen.add(key)
            uniq.append(_detach(r))
        return uniq


# ── Serialization ─────────────────────────────────────────────────────────────

def artifact_to_dict(art) -> Optional[dict]:
    """Serialize an Artifact row to the plain dict the frontend expects.

    Single source of truth for the Artifact JSON shape (mirrors frontend types.ts);
    every router returns artifacts through this so the shape can't drift.
    """
    if art is None:
        return None
    return {
        "id":           art.id,
        "session_id":   art.session_id,
        "type":         art.type,
        "parent_id":    art.parent_id,
        "branch_label": art.branch_label,
        "step":         art.step,
        "source":       art.source,
        "payload_json": art.payload_json,
        "file_path":    art.file_path,
        "file_hash":    art.file_hash,
        "mime":         art.mime,
        "created_at":   art.created_at.isoformat() if art.created_at else None,
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _detach(obj):
    """Expunge the ORM object from its session so it can be serialized freely."""
    if obj is None:
        return None
    from sqlalchemy.orm import make_transient
    make_transient(obj)
    return obj
