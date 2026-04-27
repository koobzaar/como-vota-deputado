from __future__ import annotations

import sqlite3
from pathlib import Path

from alembic.config import Config

from alembic import command


def test_alembic_upgrade_head_with_sqlite(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "migration.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    assert db_path.exists()
    with sqlite3.connect(db_path) as connection:
        theme_count = connection.execute("select count(*) from themes").fetchone()[0]
    assert theme_count >= 11
