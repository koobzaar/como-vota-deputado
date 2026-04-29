"""Tests for the ETL bulk-upsert bind-parameter chunking logic.

The original bug: ``_bulk_upsert_rows`` sent all rows in one INSERT,
exceeding asyncpg's 32,767 parameter ceiling.  The fix chunks by
parameter budget using the **table** column count, not the dict key count.

The critical subtlety this test suite catches: SQLAlchemy's
``pg_insert(table).values(dicts)`` emits columns for every model column
that has a Python-side default (e.g. ``interaction_count``), even when
the dict does not contain that key.  So the actual parameter count per
row equals ``len(table.columns)``, which may exceed ``len(row_dict)``.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from astraea.db.models import (
    Legislator,
    LegislatorTerm,
    Proposition,
    Vote,
    VotingSession,
)
from astraea.etl.service import (
    POSTGRES_BULK_UPSERT_PARAMETER_BUDGET,
    _bind_safe_chunk_size,
    _chunks,
)

# ---------------------------------------------------------------------------
# Row factories — mirror the real ETL row helpers for each model
# ---------------------------------------------------------------------------


def _make_generic_rows(n: int, cols: int) -> list[dict[str, Any]]:
    """Generate *n* fake rows each with *cols* columns."""
    return [{f"col_{c}": c for c in range(cols)} for _ in range(n)]


def _make_proposition_rows(n: int) -> list[dict[str, Any]]:
    """Rows shaped like ``_proposition_row_from_payload`` (9 dict keys)."""
    return [
        {
            "camara_id": 2_000_000 + i,
            "uri": f"https://example.com/proposicoes/{i}",
            "type_acronym": "PL",
            "type_code": 139,
            "number": i,
            "year": 2019,
            "ementa": f"Ementa {i}",
            "chamber_url": f"https://camara.leg.br/proposicoes/{i}",
            "raw_payload": {"id": i},
        }
        for i in range(n)
    ]


def _make_legislator_rows(n: int) -> list[dict[str, Any]]:
    """Rows shaped like ``_legislator_row_from_payload`` (10 dict keys)."""
    return [
        {
            "camara_id": 100_000 + i,
            "uri": f"https://example.com/deputados/{i}",
            "name": f"Deputado {i}",
            "name_normalized": f"deputado {i}",
            "current_party": "AAA",
            "current_party_normalized": "aaa",
            "current_uf": "SP",
            "current_legislature_id": 56,
            "photo_url": None,
            "email": None,
        }
        for i in range(n)
    ]


def _make_legislator_term_rows(n: int) -> list[dict[str, Any]]:
    """Rows shaped like legislator term upsert (4 dict keys)."""
    return [
        {
            "legislator_id": i,
            "legislature_id": 56,
            "party": f"P{i % 30}",
            "uf": "SP",
        }
        for i in range(n)
    ]


def _make_voting_session_rows(n: int) -> list[dict[str, Any]]:
    """Rows shaped like ``_voting_session_row_from_info`` (9 dict keys)."""
    return [
        {
            "camara_id": f"vs-{i}",
            "uri": f"https://example.com/votacoes/{i}",
            "proposition_id": 1,
            "start_at": None,
            "end_at": None,
            "description": f"Votacao {i}",
            "result": "Aprovado",
            "participation_rate": 0.5,
            "raw_payload": {"id": i},
        }
        for i in range(n)
    ]


def _make_vote_rows(n: int) -> list[dict[str, Any]]:
    """Rows shaped like vote upsert (8 dict keys)."""
    return [
        {
            "voting_session_id": 1,
            "legislator_id": i,
            "value": "SIM",
            "party": "AAA",
            "uf": "SP",
            "legislature_id": 56,
            "legislator_name": f"Deputado {i}",
            "raw_payload": {"id": i},
        }
        for i in range(n)
    ]


# Model, row factory, index columns, update columns — one entry per bulk upsert call site.
_MODEL_SPECS: list[
    tuple[type, Any, list[str], list[str]]
] = [
    (
        Proposition,
        _make_proposition_rows,
        ["camara_id"],
        ["uri", "type_acronym", "type_code", "number",
         "year", "ementa", "chamber_url", "raw_payload"],
    ),
    (
        Legislator,
        _make_legislator_rows,
        ["camara_id"],
        ["uri", "name", "name_normalized", "current_party",
         "current_party_normalized", "current_uf",
         "current_legislature_id", "photo_url", "email"],
    ),
    (
        LegislatorTerm,
        _make_legislator_term_rows,
        ["legislator_id", "legislature_id", "party", "uf"],
        [],
    ),
    (
        VotingSession,
        _make_voting_session_rows,
        ["camara_id"],
        ["uri", "proposition_id", "start_at", "end_at",
         "description", "result", "participation_rate", "raw_payload"],
    ),
    (
        Vote,
        _make_vote_rows,
        ["voting_session_id", "legislator_id"],
        ["value", "party", "uf", "legislature_id",
         "legislator_name", "raw_payload"],
    ),
]


# ---------------------------------------------------------------------------
# 1. Parametrized: every model's dict is narrower than its table
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model, row_factory",
    [(spec[0], spec[1]) for spec in _MODEL_SPECS],
    ids=[spec[0].__name__ for spec in _MODEL_SPECS],
)
def test_dict_keys_are_fewer_than_table_columns(
    model: type, row_factory: Any,
) -> None:
    """For every bulk-upserted model, table has more columns than the dict.

    This documents the gap that would cause the naive ``len(row[0])`` approach
    to underestimate the actual bind-parameter count.
    """
    rows = row_factory(1)
    dict_key_count = len(rows[0])
    table_col_count = len(model.__table__.columns)
    assert table_col_count > dict_key_count, (
        f"{model.__name__}: table has {table_col_count} columns but dict "
        f"has {dict_key_count} keys — expected table to have more"
    )


# ---------------------------------------------------------------------------
# 2. Parametrized: chunk size * table columns stays within budget
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model, row_factory",
    [(spec[0], spec[1]) for spec in _MODEL_SPECS],
    ids=[spec[0].__name__ for spec in _MODEL_SPECS],
)
def test_chunk_size_within_budget_for_all_models(
    model: type, row_factory: Any,
) -> None:
    """For every model, _bind_safe_chunk_size with table_column_count keeps
    chunks within the asyncpg bind-parameter budget.
    """
    rows = row_factory(5000)
    table_cols = len(model.__table__.columns)
    size = _bind_safe_chunk_size(
        rows, batch_size=5000, table_column_count=table_cols,
    )
    assert size >= 1
    assert size * table_cols <= POSTGRES_BULK_UPSERT_PARAMETER_BUDGET, (
        f"{model.__name__}: chunk {size} * {table_cols} cols = "
        f"{size * table_cols} params, exceeds budget "
        f"{POSTGRES_BULK_UPSERT_PARAMETER_BUDGET}"
    )


# ---------------------------------------------------------------------------
# 3. Parametrized: naive dict-key counting would blow the limit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model, row_factory",
    [(spec[0], spec[1]) for spec in _MODEL_SPECS],
    ids=[spec[0].__name__ for spec in _MODEL_SPECS],
)
def test_naive_dict_counting_exceeds_limit_or_wastes_headroom(
    model: type, row_factory: Any,
) -> None:
    """If we used dict keys instead of table columns, the chunk would be
    too large for wide models or needlessly wasteful for narrow ones.
    """
    rows = row_factory(5000)
    table_cols = len(model.__table__.columns)

    naive_size = _bind_safe_chunk_size(rows, batch_size=5000)  # no table_column_count
    safe_size = _bind_safe_chunk_size(
        rows, batch_size=5000, table_column_count=table_cols,
    )
    # The safe size must always be <= the naive size
    assert safe_size <= naive_size
    # And the naive size would produce more params with real table columns
    assert naive_size * table_cols >= safe_size * table_cols


# ---------------------------------------------------------------------------
# 4. Parametrized: total row count preserved after chunking
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model, row_factory",
    [(spec[0], spec[1]) for spec in _MODEL_SPECS],
    ids=[spec[0].__name__ for spec in _MODEL_SPECS],
)
def test_chunks_preserve_total_rows_for_all_models(
    model: type, row_factory: Any,
) -> None:
    """Chunking never drops or duplicates rows."""
    rows = row_factory(5000)
    table_cols = len(model.__table__.columns)
    max_rows = _bind_safe_chunk_size(
        rows, batch_size=5000, table_column_count=table_cols,
    )
    chunks = list(_chunks(rows, max_rows))
    total = sum(len(c) for c in chunks)
    assert total == 5000


# ---------------------------------------------------------------------------
# 5. Pure unit tests for _bind_safe_chunk_size edge cases
# ---------------------------------------------------------------------------


class TestBindSafeChunkSize:
    """Validate chunk-size edge cases."""

    def test_empty_rows_returns_batch_size(self) -> None:
        size = _bind_safe_chunk_size([], batch_size=5000)
        assert size == 5000

    def test_small_batch_not_inflated(self) -> None:
        rows = _make_generic_rows(100, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=100, table_column_count=10)
        assert size == 100

    def test_very_wide_table_single_row_chunks(self) -> None:
        rows = _make_generic_rows(10, cols=5)
        size = _bind_safe_chunk_size(
            rows, batch_size=5000, table_column_count=40000,
        )
        assert size == 1

    def test_exact_budget_boundary(self) -> None:
        cols = 100
        expected = POSTGRES_BULK_UPSERT_PARAMETER_BUDGET // cols
        rows = _make_generic_rows(500, cols=cols)
        size = _bind_safe_chunk_size(
            rows, batch_size=5000, table_column_count=cols,
        )
        assert size == expected

    def test_custom_budget(self) -> None:
        rows = _make_generic_rows(100, cols=5)
        size = _bind_safe_chunk_size(
            rows, batch_size=100, budget=20, table_column_count=5,
        )
        assert size == 4

    def test_fallback_to_dict_keys_when_no_table_count(self) -> None:
        rows = _make_generic_rows(5000, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=5000)
        assert size == POSTGRES_BULK_UPSERT_PARAMETER_BUDGET // 10

    def test_table_column_count_zero_falls_back_to_dict(self) -> None:
        rows = _make_generic_rows(5000, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=5000, table_column_count=0)
        assert size == POSTGRES_BULK_UPSERT_PARAMETER_BUDGET // 10

    def test_single_column_table(self) -> None:
        rows = _make_generic_rows(50000, cols=1)
        size = _bind_safe_chunk_size(rows, batch_size=50000, table_column_count=1)
        assert size == POSTGRES_BULK_UPSERT_PARAMETER_BUDGET  # 30000

    def test_batch_size_one(self) -> None:
        rows = _make_generic_rows(1, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=1, table_column_count=10)
        assert size == 1


# ---------------------------------------------------------------------------
# 6. Chunk mechanics
# ---------------------------------------------------------------------------


class TestChunksMechanics:
    """Verify _chunks itself (independent of bind-safety)."""

    def test_empty_list_no_chunks(self) -> None:
        assert list(_chunks([], 100)) == []

    def test_exact_multiple(self) -> None:
        chunks = list(_chunks(list(range(9)), 3))
        assert chunks == [[0, 1, 2], [3, 4, 5], [6, 7, 8]]

    def test_remainder_chunk(self) -> None:
        chunks = list(_chunks(list(range(10)), 3))
        assert len(chunks) == 4
        assert chunks[-1] == [9]

    def test_size_larger_than_list(self) -> None:
        chunks = list(_chunks([1, 2], 100))
        assert chunks == [[1, 2]]


# ---------------------------------------------------------------------------
# 7. Integration: _bulk_upsert_rows splits using each real model's table
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model, row_factory, index_columns, update_columns",
    _MODEL_SPECS,
    ids=[spec[0].__name__ for spec in _MODEL_SPECS],
)
@pytest.mark.asyncio
async def test_bulk_upsert_splits_using_real_model_table(
    model: type,
    row_factory: Any,
    index_columns: list[str],
    update_columns: list[str],
) -> None:
    """_bulk_upsert_rows must issue multiple INSERTs when 5000 rows exceed the
    bind-parameter budget for each model's real table column count.
    """
    from astraea.etl.service import CamaraETL

    mock_session = AsyncMock()
    rows = row_factory(5000)

    etl = CamaraETL(
        sessionmaker=MagicMock(),
        client=MagicMock(),
        batch_size=5000,
    )

    with patch("astraea.etl.service.pg_insert") as mock_pg_insert:
        mock_insert_stmt = MagicMock()
        mock_insert_stmt.on_conflict_do_update.return_value = MagicMock()
        mock_insert_stmt.on_conflict_do_nothing.return_value = MagicMock()
        mock_insert_stmt.excluded = MagicMock()
        mock_pg_insert.return_value.values.return_value = mock_insert_stmt

        await etl._bulk_upsert_rows(
            mock_session,
            model,
            rows,
            index_columns=index_columns,
            update_columns=update_columns,
        )

    table_cols = len(model.__table__.columns)
    call_count = mock_session.execute.call_count

    # Every model with table_cols > budget/5000 should split
    expected_max_rows = min(5000, max(1, POSTGRES_BULK_UPSERT_PARAMETER_BUDGET // table_cols))
    if expected_max_rows < 5000:
        assert call_count >= 2, (
            f"{model.__name__}: expected >= 2 statements "
            f"(max_rows={expected_max_rows}, table_cols={table_cols}) "
            f"but got {call_count}"
        )

    # Verify every chunk's params stay within budget
    for call_args in mock_pg_insert.return_value.values.call_args_list:
        chunk = call_args[0][0]
        assert len(chunk) * table_cols <= POSTGRES_BULK_UPSERT_PARAMETER_BUDGET, (
            f"{model.__name__}: chunk of {len(chunk)} rows * {table_cols} cols = "
            f"{len(chunk) * table_cols} params, exceeds budget"
        )


@pytest.mark.asyncio
async def test_bulk_upsert_empty_rows_is_noop() -> None:
    """_bulk_upsert_rows must short-circuit on empty rows."""
    from astraea.etl.service import CamaraETL

    mock_session = AsyncMock()
    etl = CamaraETL(sessionmaker=MagicMock(), client=MagicMock(), batch_size=5000)

    await etl._bulk_upsert_rows(
        mock_session, Proposition, [],
        index_columns=["camara_id"],
        update_columns=["uri"],
    )
    mock_session.execute.assert_not_called()
