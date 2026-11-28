"""Keep the email written for each case of a notification: ``notifications.email_drafts`` (JSON, nullable).

Reopening the email of a case shows the one already written instead of asking Claude again; it is dropped once the
email leaves.

Re-runnable.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.database import engine

_TABLE: str = "notifications"
_COLUMN: str = "email_drafts"


def run_migration(target_engine: Engine = engine) -> None:
    """Add the column when it is missing."""
    existing_columns: set[str] = {column["name"] for column in inspect(target_engine).get_columns(_TABLE)}
    if _COLUMN in existing_columns:
        return
    with target_engine.connect() as conn:
        conn.execute(text(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} JSON NULL"))
        conn.commit()


if __name__ == "__main__":
    run_migration()
    print("notifications.email_drafts ensured.")
