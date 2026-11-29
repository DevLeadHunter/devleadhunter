"""File each notification under its product module: add ``notifications.module_key`` and fill it for the stored ones.

A notification a module raised carries its key as category, or its tag at the head of its body (« 🛠️ Entretien de
sites · … »), as its pushes, its page visits and its SMS do: it takes that module. Every other notification stays with
the websites module, the emails' ones included: a stored notification does not name the email it tells of.

Re-runnable.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import ColumnElement, inspect, or_, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.database import engine
from core.product_modules.contract import WEBSITES_MODULE_KEY, ProductModule
from core.product_modules.registry import product_module_registry
from models.notification import Notification

_TABLE: str = "notifications"
_COLUMN: str = "module_key"
_INDEX: str = "ix_notifications_module_key"


def run_migration(target_engine: Engine = engine) -> None:
    """Add the column and its index when missing, then file the stored notifications of each module under it."""
    inspector = inspect(target_engine)
    existing_columns: set[str] = {column["name"] for column in inspector.get_columns(_TABLE)}
    existing_indexes: set[str | None] = {index["name"] for index in inspector.get_indexes(_TABLE)}
    with target_engine.connect() as conn:
        if _COLUMN not in existing_columns:
            conn.execute(
                text(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} VARCHAR(64) NOT NULL DEFAULT '{WEBSITES_MODULE_KEY}'")
            )
        if _INDEX not in existing_indexes:
            conn.execute(text(f"CREATE INDEX {_INDEX} ON {_TABLE} ({_COLUMN})"))
        conn.commit()
    with Session(target_engine) as db:
        for module in product_module_registry.installed():
            db.execute(
                update(Notification)
                .where(Notification.module_key == WEBSITES_MODULE_KEY, _raised_by(module))
                .values(module_key=module.key)
                .execution_options(synchronize_session=False)
            )
        db.commit()


def _raised_by(module: ProductModule) -> ColumnElement[bool]:
    """
    Whether a stored notification was raised for a module.

    Args:
        module: An installed product module.

    Returns:
        The condition: its key as category, or its tag at the head of the body.
    """
    if not module.notification_tag:
        return Notification.category == module.key
    return or_(
        Notification.category == module.key,
        Notification.body.startswith(f"{module.notification_tag} ·", autoescape=True),
    )


if __name__ == "__main__":
    run_migration()
    print("notifications.module_key ensured and filled for the notifications of each module.")
