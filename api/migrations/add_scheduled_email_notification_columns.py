"""Let a scheduled email carry a notification's email, sent the next morning by the scheduled emails' worker.

Adds ``notification_id``, ``case_key``, ``subject`` and ``body_text`` to ``scheduled_emails``, and lets ``body_html``
be empty: a notification's email is written as plain text.

Re-runnable.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.database import engine

_TABLE: str = "scheduled_emails"
_ADDED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("notification_id", "INT NULL"),
    ("case_key", "VARCHAR(64) NULL"),
    ("subject", "VARCHAR(300) NULL"),
    ("body_text", "TEXT NULL"),
)
_NOTIFICATION_INDEX: str = "ix_scheduled_emails_notification_id"


def run_migration(target_engine: Engine = engine) -> None:
    """Add the missing columns and their index, and make ``body_html`` nullable on MySQL."""
    columns: dict[str, dict[str, Any]] = {
        str(column["name"]): dict(column) for column in inspect(target_engine).get_columns(_TABLE)
    }
    indexes: set[str] = {str(index["name"]) for index in inspect(target_engine).get_indexes(_TABLE)}
    with target_engine.connect() as conn:
        for name, definition in _ADDED_COLUMNS:
            if name not in columns:
                conn.execute(text(f"ALTER TABLE {_TABLE} ADD COLUMN {name} {definition}"))
        if _NOTIFICATION_INDEX not in indexes:
            conn.execute(text(f"CREATE INDEX {_NOTIFICATION_INDEX} ON {_TABLE} (notification_id)"))
        if target_engine.dialect.name == "mysql" and not columns["body_html"]["nullable"]:
            conn.execute(text(f"ALTER TABLE {_TABLE} MODIFY COLUMN body_html TEXT NULL"))
        conn.commit()


if __name__ == "__main__":
    run_migration()
    print("scheduled_emails notification columns ensured.")
