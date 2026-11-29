"""Let a scheduled email carry an email written from a module's own pages, sent later through that module.

Adds ``module_key`` to ``scheduled_emails``; ``case_key`` then names the module's record the email was written for.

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

_TABLE: str = "scheduled_emails"


def run_migration(target_engine: Engine = engine) -> None:
    """Add the ``module_key`` column when it is missing."""
    columns: set[str] = {str(column["name"]) for column in inspect(target_engine).get_columns(_TABLE)}
    if "module_key" in columns:
        return
    with target_engine.connect() as conn:
        conn.execute(text(f"ALTER TABLE {_TABLE} ADD COLUMN module_key VARCHAR(64) NULL"))
        conn.commit()


if __name__ == "__main__":
    run_migration()
    print("scheduled_emails module_key ensured.")
