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
        user_votes_columns = {
            row[1]: {"notnull": row[3], "default": row[4]}
            for row in connection.execute("pragma table_info(user_votes)").fetchall()
        }
        legislator_columns = {
            row[1] for row in connection.execute("pragma table_info(legislators)").fetchall()
        }
        legislator_orgao_columns = {
            row[1]: row[2]
            for row in connection.execute("pragma table_info(legislator_orgaos)").fetchall()
        }
        connection.execute("insert into users (auth_subject) values ('migration-user')")
        connection.execute(
            """
            insert into propositions (camara_id, type_acronym, number, year, ementa)
            values (123, 'PL', 10, 2026, 'Migration proposition')
            """
        )
        connection.execute(
            "insert into user_votes (user_id, proposition_id, value) values (1, 1, 'FOR')"
        )
        inserted_vote = connection.execute(
            "select weight, active from user_votes where user_id = 1 and proposition_id = 1"
        ).fetchone()
    assert theme_count >= 11
    assert "active" in user_votes_columns
    assert user_votes_columns["active"]["notnull"] == 1
    assert user_votes_columns["active"]["default"] in {"1", "true", "TRUE"}
    assert inserted_vote == (1.0, 1)
    assert "name_normalized" in legislator_columns
    assert "current_party_normalized" in legislator_columns
    assert legislator_orgao_columns["orgao_nome"].upper() == "TEXT"
