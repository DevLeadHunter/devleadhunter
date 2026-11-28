"""Give a notification what its detail page needs: ``payload``, ``attachments`` and ``decisions`` (JSON, nullable).

``payload`` names what a product module's notification is about (its site, the missions of a pass); ``attachments``
keeps the screenshots taken for the page; ``decisions`` keeps the owner's « no email » answers. The notifications
already stored keep NULL: their module reads what they are about from their link and their date.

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
_COLUMNS: tuple[str, ...] = ("payload", "attachments", "decisions")


def run_migration(target_engine: Engine = engine) -> None:
    """Add each column that is missing."""
    existing_columns: set[str] = {column["name"] for column in inspect(target_engine).get_columns(_TABLE)}
    with target_engine.connect() as conn:
        for column in _COLUMNS:
            if column not in existing_columns:
                conn.execute(text(f"ALTER TABLE {_TABLE} ADD COLUMN {column} JSON NULL"))
        conn.commit()


if __name__ == "__main__":
    run_migration()
    print("notifications.payload, attachments and decisions ensured.")
