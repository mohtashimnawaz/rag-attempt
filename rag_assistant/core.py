from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
import json


CHUNK_SIZE = 1200
CHUNK_OVERLAP = 160
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


@dataclass(frozen=True)
class RetrievedChunk:
    filename: str
    page: int | None
    content: str


def database_path() -> Path:
    return Path(os.environ.get("RAG_DB_PATH", "./data/rag.sqlite3"))


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                role TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY,
                filename TEXT NOT NULL,
                uploaded_by TEXT NOT NULL REFERENCES users(username),
                content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                original_data BLOB,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS document_roles (
                document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                PRIMARY KEY (document_id, role)
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY,
                document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                page INTEGER,
                content TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS chunk_search USING fts5(
                content,
                tokenize = 'unicode61'
            );
            CREATE INDEX IF NOT EXISTS document_roles_role_idx
                ON document_roles(role);
            """
        )
        document_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(documents)")
        }
        if "content_type" not in document_columns:
            db.execute(
                "ALTER TABLE documents ADD COLUMN content_type TEXT NOT NULL "
                "DEFAULT 'application/octet-stream'"
            )
        if "original_data" not in document_columns:
            db.execute("ALTER TABLE documents ADD COLUMN original_data BLOB")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                sources TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS chat_messages_username_created_idx
                ON chat_messages(username, created_at);
            """
        )


def validate_role(role: str) -> str:
    normalized = role.strip().lower()
    if not ROLE_PATTERN.fullmatch(normalized):
        raise ValueError("Roles must start with a letter and contain only letters, digits, _ or -.")
    return normalized


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    if len(password) < 12:
        raise ValueError("Passwords must be at least 12 characters long.")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return salt, digest


def add_user(username: str, password: str, role: str) -> None:
    username = username.strip()
    if not username or len(username) > 64:
        raise ValueError("Username must contain between 1 and 64 characters.")
    role = validate_role(role)
    salt, digest = hash_password(password)
    with connect() as db:
        db.execute(
            "INSERT INTO users (username, password_salt, password_hash, role) VALUES (?, ?, ?, ?)",
            (username, salt, digest, role),
        )


def authenticate(username: str, password: str) -> str | None:
    with connect() as db:
        user = db.execute(
            "SELECT password_salt, password_hash, role FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
    if user is None:
        return None
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), user["password_salt"], 310_000
    )
    return user["role"] if secrets.compare_digest(candidate, user["password_hash"]) else None


def available_roles() -> list[str]:
    with connect() as db:
        rows = db.execute("SELECT DISTINCT role FROM users WHERE role != 'admin' ORDER BY role")
        return [row["role"] for row in rows]


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(text[start:end].strip())
        if end == len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def add_document(
    filename: str,
    uploader: str,
    roles: Iterable[str],
    pages: list[tuple[int | None, str]],
    content_type: str = "application/octet-stream",
    original_data: bytes | None = None,
) -> int:
    role_set = sorted({validate_role(role) for role in roles})
    if not role_set:
        raise ValueError("Select at least one role that may access this document.")
    chunks = [
        (page, content)
        for page, page_text in pages
        for content in chunk_text(page_text)
    ]
    if not chunks:
        raise ValueError("The file contains no searchable text.")
    with connect() as db:
        existing_roles = {
            row["role"] for row in db.execute("SELECT DISTINCT role FROM users")
        }
        unknown = set(role_set) - existing_roles
        if unknown:
            raise ValueError(f"Unknown role(s): {', '.join(sorted(unknown))}.")
        cursor = db.execute(
            "INSERT INTO documents "
            "(filename, uploaded_by, content_type, original_data) VALUES (?, ?, ?, ?)",
            (filename, uploader, content_type, original_data),
        )
        document_id = cursor.lastrowid
        db.executemany(
            "INSERT INTO document_roles (document_id, role) VALUES (?, ?)",
            [(document_id, role) for role in role_set],
        )
        for page, content in chunks:
            chunk_cursor = db.execute(
                "INSERT INTO chunks (document_id, page, content) VALUES (?, ?, ?)",
                (document_id, page, content),
            )
            db.execute(
                "INSERT INTO chunk_search (rowid, content) VALUES (?, ?)",
                (chunk_cursor.lastrowid, content),
            )
        return int(document_id)


def search_documents(question: str, role: str, limit: int = 5) -> list[RetrievedChunk]:
    terms = re.findall(r"[\w-]+", question, flags=re.UNICODE)
    if not terms:
        return []
    match_query = " OR ".join(f'"{term}"' for term in terms[:20])
    with connect() as db:
        rows = db.execute(
            """
            SELECT d.filename, c.page, c.content
            FROM chunk_search AS s
            JOIN chunks AS c ON c.id = s.rowid
            JOIN documents AS d ON d.id = c.document_id
            WHERE chunk_search MATCH ?
              AND (? = 'admin' OR EXISTS (
                  SELECT 1 FROM document_roles AS dr
                  WHERE dr.document_id = d.id AND dr.role = ?
              ))
            ORDER BY bm25(chunk_search)
            LIMIT ?
            """,
            (match_query, role, role, min(max(limit, 1), 10)),
        ).fetchall()
    return [
        RetrievedChunk(filename=row["filename"], page=row["page"], content=row["content"])
        for row in rows
    ]


def list_documents(
    role: str,
    search: str = "",
    limit: int = 20,
    offset: int = 0,
) -> dict[str, object]:
    with connect() as db:
        pattern = f"%{search.strip()}%"
        access_clause = "? = 'admin' OR dr.role = ?"
        rows = db.execute(
            """
            SELECT DISTINCT d.id, d.filename, d.created_at,
                COALESCE(GROUP_CONCAT(DISTINCT dr.role), '') AS roles
            FROM documents AS d
            LEFT JOIN document_roles AS dr ON dr.document_id = d.id
            WHERE d.filename LIKE ? AND (? = 'admin' OR dr.role = ?)
            GROUP BY d.id, d.filename, d.created_at
            ORDER BY d.created_at DESC, d.filename
            LIMIT ? OFFSET ?
            """,
            (pattern, role, role, min(max(limit, 1), 100), max(offset, 0)),
        ).fetchall()
        count_row = db.execute(
            """
            SELECT COUNT(DISTINCT d.id) AS total
            FROM documents AS d
            LEFT JOIN document_roles AS dr ON dr.document_id = d.id
            WHERE d.filename LIKE ? AND (? = 'admin' OR dr.role = ?)
            """,
            (pattern, role, role),
        ).fetchone()
    return {
        "documents": [
            {
                "id": row["id"],
                "filename": row["filename"],
                "created_at": row["created_at"],
                "roles": sorted(role for role in row["roles"].split(",") if role),
            }
            for row in rows
        ],
        "total": count_row["total"],
    }


def update_document_roles(document_id: int, roles: Iterable[str]) -> bool:
    role_set = sorted({validate_role(role) for role in roles})
    if not role_set:
        raise ValueError("Select at least one role that may access this document.")
    with connect() as db:
        exists = db.execute(
            "SELECT 1 FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if exists is None:
            return False
        existing_roles = {
            row["role"] for row in db.execute("SELECT DISTINCT role FROM users")
        }
        unknown = set(role_set) - existing_roles
        if unknown:
            raise ValueError(f"Unknown role(s): {', '.join(sorted(unknown))}.")
        db.execute("DELETE FROM document_roles WHERE document_id = ?", (document_id,))
        db.executemany(
            "INSERT INTO document_roles (document_id, role) VALUES (?, ?)",
            [(document_id, role) for role in role_set],
        )
    return True


def get_document(document_id: int) -> sqlite3.Row | None:
    with connect() as db:
        return db.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()


def list_users() -> list[dict[str, str]]:
    with connect() as db:
        rows = db.execute(
            "SELECT username, role FROM users ORDER BY role, username"
        ).fetchall()
    return [{"username": row["username"], "role": row["role"]} for row in rows]


def update_user(username: str, role: str) -> bool:
    role = validate_role(role)
    with connect() as db:
        existing_roles = {row["role"] for row in db.execute("SELECT DISTINCT role FROM users")}
        if role not in existing_roles:
            raise ValueError(f"Unknown role: {role}.")
        result = db.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
    return result.rowcount == 1


def delete_user(username: str) -> bool:
    with connect() as db:
        user = db.execute(
            "SELECT role FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user is None:
            return False
        if user["role"] == "admin":
            admin_count = db.execute(
                "SELECT COUNT(*) AS count FROM users WHERE role = 'admin'"
            ).fetchone()["count"]
            if admin_count <= 1:
                raise ValueError("Cannot delete the last administrator.")
        db.execute("DELETE FROM users WHERE username = ?", (username,))
    return True


def change_password(username: str, current_password: str, new_password: str) -> bool:
    if authenticate(username, current_password) is None:
        return False
    salt, digest = hash_password(new_password)
    with connect() as db:
        db.execute(
            "UPDATE users SET password_salt = ?, password_hash = ? WHERE username = ?",
            (salt, digest, username),
        )
    return True


def reset_password(username: str, new_password: str) -> bool:
    salt, digest = hash_password(new_password)
    with connect() as db:
        result = db.execute(
            "UPDATE users SET password_salt = ?, password_hash = ? WHERE username = ?",
            (salt, digest, username),
        )
    return result.rowcount == 1


def add_chat_message(username: str, question: str, answer: str, sources: Iterable[dict]) -> None:
    with connect() as db:
        db.execute(
            "INSERT INTO chat_messages (username, question, answer, sources) "
            "VALUES (?, ?, ?, ?)",
            (username, question, answer, json.dumps(list(sources))),
        )


def list_chat_history(username: str, limit: int = 20) -> list[dict[str, object]]:
    with connect() as db:
        rows = db.execute(
            "SELECT id, question, answer, sources, created_at "
            "FROM chat_messages WHERE username = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (username, min(max(limit, 1), 100)),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "question": row["question"],
            "answer": row["answer"],
            "sources": json.loads(row["sources"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def delete_document(document_id: int) -> bool:
    with connect() as db:
        exists = db.execute(
            "SELECT 1 FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if exists is None:
            return False
        chunk_ids = [
            row["id"]
            for row in db.execute(
                "SELECT id FROM chunks WHERE document_id = ?", (document_id,)
            )
        ]
        db.executemany(
            "DELETE FROM chunk_search WHERE rowid = ?",
            [(chunk_id,) for chunk_id in chunk_ids],
        )
        db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    return True
