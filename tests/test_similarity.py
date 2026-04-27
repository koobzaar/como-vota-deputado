from __future__ import annotations

import pytest

from astraea.api.schemas import ConfidenceLevel
from astraea.db.models import UserVoteValue, VoteValue
from astraea.similarity import (
    accordance,
    bayesian_smoothed_similarity,
    score_from_proposition_accordances,
    wilson_lower_bound,
)


def test_piecewise_accordance_values() -> None:
    assert accordance(UserVoteValue.FOR, VoteValue.SIM, 1.0) == 1.0
    assert accordance(UserVoteValue.FOR, VoteValue.NAO, 1.0) == 0.0
    assert accordance(UserVoteValue.AGAINST, VoteValue.NAO, 1.0) == 1.0
    assert accordance(UserVoteValue.AGAINST, VoteValue.SIM, 1.0) == 0.0
    assert accordance(UserVoteValue.FOR, VoteValue.ABSTENCAO, 1.0) == 0.5
    assert accordance(UserVoteValue.FOR, VoteValue.AUSENCIA, 0.8) == pytest.approx(0.18)


def test_bayesian_smoothing_regresses_sparse_scores_to_global_mean() -> None:
    assert bayesian_smoothed_similarity(
        observed_sum=1.0,
        effective_sample_size=1,
        global_mean=0.48,
        prior_strength=4.0,
    ) == pytest.approx(0.584)


def test_wilson_lower_bound_and_confidence_metadata() -> None:
    score = score_from_proposition_accordances(
        proposition_accordances=[1.0, 1.0],
        global_mean=0.48,
        prior_strength=4.0,
    )

    assert score.raw_score == 1.0
    assert score.smoothed_score == pytest.approx((2.0 + 4.0 * 0.48) / 6.0)
    assert score.effective_sample_size == 2.0
    assert score.wilson_lower == pytest.approx(wilson_lower_bound(1.0, 2))
    assert score.confidence == ConfidenceLevel.LOW


def test_weighted_similarity_uses_weight_sum_as_effective_sample_size() -> None:
    score = score_from_proposition_accordances(
        proposition_accordances=[0.5, 1.0],
        weights=[2.0, 0.5],
        global_mean=0.48,
        prior_strength=4.0,
    )

    assert score.raw_score == pytest.approx(0.6)
    assert score.effective_sample_size == pytest.approx(2.5)
    assert score.smoothed_score == pytest.approx((1.5 + 4.0 * 0.48) / 6.5)
    assert score.wilson_lower == pytest.approx(wilson_lower_bound(0.6, 2.5))


def test_weighted_raw_score_is_scale_invariant() -> None:
    score = score_from_proposition_accordances(
        proposition_accordances=[0.2, 0.8, 1.0],
        weights=[0.5, 1.0, 2.0],
        global_mean=0.48,
        prior_strength=0.0,
    )
    scaled_score = score_from_proposition_accordances(
        proposition_accordances=[0.2, 0.8, 1.0],
        weights=[1.0, 2.0, 4.0],
        global_mean=0.48,
        prior_strength=0.0,
    )

    assert score.raw_score == pytest.approx(scaled_score.raw_score)
    assert score.smoothed_score == pytest.approx(scaled_score.smoothed_score)
