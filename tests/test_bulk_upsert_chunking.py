"""Tests for the ETL bulk-upsert bind-parameter chunking logic."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from astraea.etl.service import (
    POSTGRES_BULK_UPSERT_PARAMETER_BUDGET,
    _bind_safe_chunk_size,
    _chunks,
)

# ---------------------------------------------------------------------------
# Pure unit tests for _bind_safe_chunk_size
# ---------------------------------------------------------------------------


def _make_rows(n: int, cols: int) -> list[dict[str, Any]]:
    """Generate *n* fake rows each with *cols* columns."""
    return [{f"col_{c}": c for c in range(cols)} for _ in range(n)]


class TestBindSafeChunkSize:
    """Validate chunk-size calculation against the parameter budget."""

    def test_proposition_shaped_rows_fit_budget(self) -> None:
        """5000 rows * 10 cols = 50,000 params; should cap at 3000 rows."""
        rows = _make_rows(5000, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=5000)
        assert size <= 3000
        # Must still be positive
        assert size >= 1
        # Verify: size * 10 <= budget
        assert size * 10 <= POSTGRES_BULK_UPSERT_PARAMETER_BUDGET

    def test_small_batch_not_inflated(self) -> None:
        """When batch_size is already under the limit, it stays unchanged."""
        rows = _make_rows(100, cols=10)
        size = _bind_safe_chunk_size(rows, batch_size=100)
        assert size == 100

    def test_empty_rows_returns_batch_size(self) -> None:
        """Empty row list should short-circuit to batch_size."""
        size = _bind_safe_chunk_size([], batch_size=5000)
        assert size == 5000

    def test_very_wide_rows_produce_single_row_chunks(self) -> None:
        """Rows with > budget columns must still produce at least 1 row per chunk."""
        rows = _make_rows(10, cols=40000)
        size = _bind_safe_chunk_size(rows, batch_size=5000)
        assert size == 1

    def test_exact_budget_boundary(self) -> None:
        """Rows that exactly fill the budget should produce size = 1 chunk of budget/cols."""
        cols = 100
        budget = POSTGRES_BULK_UPSERT_PARAMETER_BUDGET
        expected = budget // cols  # 300
        rows = _make_rows(500, cols=cols)
        size = _bind_safe_chunk_size(rows, batch_size=5000)
        assert size == expected

    def test_custom_budget(self) -> None:
        """Callers can pass a custom budget for testing."""
        rows = _make_rows(100, cols=5)
        size = _bind_safe_chunk_size(rows, batch_size=100, budget=20)
        assert size == 4  # 20 // 5


class TestChunksWithBindSafe:
    """Verify that _chunks driven by _bind_safe_chunk_size produces correct splits."""

    def test_proposition_chunks_count(self) -> None:
        """5000 rows / 3000 max = ceil(5000/3000) = 2 chunks."""
        rows = _make_rows(5000, cols=10)
        max_rows = _bind_safe_chunk_size(rows, batch_size=5000)
        chunks = list(_chunks(rows, max_rows))
        assert len(chunks) == 2
        assert len(chunks[0]) == max_rows
        assert len(chunks[1]) == 5000 - max_rows
        # Total rows preserved
        assert sum(len(c) for c in chunks) == 5000

    def test_empty_list_no_chunks(self) -> None:
        """Empty input produces zero chunks."""
        chunks = list(_chunks([], 100))
        assert chunks == []

    def test_wide_rows_each_gets_own_chunk(self) -> None:
        """Very wide rows result in one row per chunk."""
        rows = _make_rows(3, cols=40000)
        max_rows = _bind_safe_chunk_size(rows, batch_size=5000)
        chunks = list(_chunks(rows, max_rows))
        assert len(chunks) == 3
        assert all(len(c) == 1 for c in chunks)


# ---------------------------------------------------------------------------
# Integration-style test: _bulk_upsert_rows executes multiple statements
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bulk_upsert_splits_into_multiple_statements() -> None:
    """Verify _bulk_upsert_rows issues more than one INSERT when rows exceed the budget."""
    from astraea.etl.service import CamaraETL

    # Build a mock session whose execute() is an AsyncMock
    mock_session = AsyncMock()

    # Build a minimal mock table with the columns we reference
    col_names = [f"col_{i}" for i in range(10)] + ["camara_id", "updated_at"]
    mock_columns = {}
    for name in col_names:
        col = MagicMock()
        col.name = name
        mock_columns[name] = col
    mock_table = MagicMock()
    mock_table_c = MagicMock()
    mock_table_c.__getitem__ = lambda self, key: mock_columns[key]
    mock_table_c.__contains__ = lambda self, key: key in mock_columns
    mock_table.c = mock_table_c

    # Build a minimal mock model
    mock_model = MagicMock()
    mock_model.__table__ = mock_table

    # 5000 proposition-shaped rows, 10 columns → must split
    rows = _make_rows(5000, cols=10)
    # Give each row a unique camara_id so deduplication does not collapse them
    for i, row in enumerate(rows):
        row["camara_id"] = i

    etl = CamaraETL(
        sessionmaker=MagicMock(),
        client=MagicMock(),
        batch_size=5000,
    )

    with patch("astraea.etl.service.pg_insert") as mock_pg_insert:
        # Make pg_insert return a chainable mock
        mock_insert_stmt = MagicMock()
        mock_insert_stmt.on_conflict_do_update.return_value = MagicMock()
        mock_insert_stmt.excluded = MagicMock()
        mock_pg_insert.return_value.values.return_value = mock_insert_stmt

        await etl._bulk_upsert_rows(
            mock_session,
            mock_model,
            rows,
            index_columns=["camara_id"],
            update_columns=["col_1", "col_2"],
        )

    # With 10 cols and budget 30000, max rows per statement = 3000
    # 5000 rows → ceil(5000/3000) = 2 statements
    assert mock_session.execute.call_count == 2
