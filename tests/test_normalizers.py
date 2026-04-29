from __future__ import annotations

import datetime as dt

import pytest

from astraea.camara.normalizers import infer_legislature_id, normalize_vote_value, parse_datetime
from astraea.db.models import VoteValue


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Sim", VoteValue.SIM),
        ("Não", VoteValue.NAO),
        ("Nao", VoteValue.NAO),
        ("Abstenção", VoteValue.ABSTENCAO),
        ("Obstrução", VoteValue.ABSTENCAO),
        ("Ausência", VoteValue.AUSENCIA),
    ],
)
def test_normalize_vote_value(raw: str, expected: VoteValue) -> None:
    assert normalize_vote_value(raw) == expected


def test_normalize_vote_value_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        normalize_vote_value("Preferiu nao responder")


def test_parse_datetime_accepts_z_suffix() -> None:
    parsed = parse_datetime("2023-10-27T14:00:00Z")
    assert parsed == dt.datetime(2023, 10, 27, 14, 0, tzinfo=dt.UTC)


def test_infer_legislature_id_from_year() -> None:
    assert infer_legislature_id(dt.datetime(2001, 12, 31, tzinfo=dt.UTC)) == 51
    assert infer_legislature_id(dt.datetime(2019, 1, 1, tzinfo=dt.UTC)) == 56
    assert infer_legislature_id(dt.datetime(2023, 1, 1, tzinfo=dt.UTC)) == 57
    assert infer_legislature_id(dt.datetime(2027, 1, 1, tzinfo=dt.UTC)) == 58
    assert infer_legislature_id(dt.datetime(1986, 12, 31, tzinfo=dt.UTC)) is None
