"""File each campaign under the module it was created from: add ``campaigns.created_from_module_key`` and fill it.

A campaign's module is read from its messages (the module whose offer its templates sell); this column only files a
campaign none of whose messages is chosen yet. A campaign whose messages are chosen takes the module they sell, the one
it was created from as far as anyone can tell; every other campaign stays with the websites module.

Re-runnable.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.database import engine
from core.product_modules.contract import WEBSITES_MODULE_KEY
from models.campaign import Campaign
from services.campaign_module_service import campaign_module_service

_TABLE: str = "campaigns"
_COLUMN: str = "created_from_module_key"


def run_migration(target_engine: Engine = engine) -> None:
    """Add the column when missing, then file each campaign whose messages are chosen under the module they sell."""
    existing_columns: set[str] = {column["name"] for column in inspect(target_engine).get_columns(_TABLE)}
    with target_engine.connect() as conn:
        if _COLUMN not in existing_columns:
            conn.execute(
                text(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} VARCHAR(64) NOT NULL DEFAULT '{WEBSITES_MODULE_KEY}'")
            )
        conn.commit()
    with Session(target_engine) as db:
        campaigns: list[Campaign] = list(db.execute(select(Campaign)).scalars())
        module_keys: dict[int, str] = campaign_module_service.resolve_module_keys(db, campaigns)
        for campaign in campaigns:
            campaign.created_from_module_key = module_keys[campaign.id]
        db.commit()


if __name__ == "__main__":
    run_migration()
    print("campaigns.created_from_module_key ensured and filled for the campaigns whose messages are chosen.")
