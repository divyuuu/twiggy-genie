"""Load data/ into the database: python -m app.seed

Safe to repeat. Rows are matched by their dataset id, so nothing is duplicated and any
changed value goes back to the dataset's.
"""

import asyncio
import json
from itertools import batched
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db import engine
from app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parents[2] / "data"
BATCH = 500  # Postgres allows 32,767 values in one statement.


async def upsert(connection: AsyncConnection, model: type, rows: list[dict]) -> None:
    for batch in batched(rows, BATCH):
        statement = insert(model).values(list(batch))
        changes = {name: statement.excluded[name] for name in batch[0] if name != "id"}
        await connection.execute(
            statement.on_conflict_do_update(index_elements=["id"], set_=changes)
        )


async def main() -> None:
    async with engine.begin() as connection:  # All or nothing.
        for model, name in ((Restaurant, "restaurants"), (Dish, "dishes")):
            rows = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
            await upsert(connection, model, rows)
            print(f"{name}: {len(rows)}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
