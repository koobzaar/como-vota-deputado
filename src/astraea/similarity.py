from __future__ import annotations

import math
from dataclasses import dataclass

from astraea.api.schemas import ConfidenceLevel
from astraea.db.models import UserVoteValue, VoteValue


@dataclass(frozen=True)
class SimilarityScore:
    raw_score: float
    smoothed_score: float
    overlap_count: int
    effective_sample_size: float
    wilson_lower: float
    confidence: ConfidenceLevel


def clamp_score(value: float) -> float:
    return min(1.0, max(0.0, value))


def accordance(
    user_vote: UserVoteValue,
    legislator_vote: VoteValue,
    participation_rate: float,
) -> float:
    if legislator_vote == VoteValue.ABSTENCAO:
        return 0.5
    if legislator_vote == VoteValue.AUSENCIA:
        participation = clamp_score(participation_rate)
        return 0.5 * (1 - participation**2)

    user_position = 1 if user_vote == UserVoteValue.FOR else -1
    legislator_position = 1 if legislator_vote == VoteValue.SIM else -1
    return 1.0 if user_position == legislator_position else 0.0


def bayesian_smoothed_similarity(
    observed_sum: float,
    effective_sample_size: float,
    global_mean: float,
    prior_strength: float,
) -> float:
    if effective_sample_size <= 0:
        return clamp_score(global_mean)
    if prior_strength <= 0:
        return clamp_score(observed_sum / effective_sample_size)
    return clamp_score(
        (observed_sum + prior_strength * global_mean)
        / (effective_sample_size + prior_strength)
    )


def wilson_lower_bound(proportion: float, sample_size: float, z: float = 1.96) -> float:
    if sample_size <= 0:
        return 0.0

    p = clamp_score(proportion)
    denominator = 1 + (z**2 / sample_size)
    center = p + (z**2 / (2 * sample_size))
    margin = z * math.sqrt(
        (p * (1 - p) / sample_size) + (z**2 / (4 * sample_size**2))
    )
    return clamp_score((center - margin) / denominator)


def confidence_level(raw_score: float, sample_size: float) -> ConfidenceLevel:
    if sample_size <= 0:
        return ConfidenceLevel.LOW

    margin = clamp_score(raw_score) - wilson_lower_bound(raw_score, sample_size)
    if sample_size >= 20 and margin <= 0.15:
        return ConfidenceLevel.HIGH
    if sample_size >= 5 and margin <= 0.30:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def score_from_proposition_accordances(
    proposition_accordances: list[float],
    global_mean: float,
    prior_strength: float,
    weights: list[float] | None = None,
) -> SimilarityScore:
    overlap_count = len(proposition_accordances)
    if overlap_count == 0:
        return SimilarityScore(
            raw_score=0.0,
            smoothed_score=clamp_score(global_mean),
            overlap_count=0,
            effective_sample_size=0.0,
            wilson_lower=0.0,
            confidence=ConfidenceLevel.LOW,
        )

    if weights is None:
        weights = [1.0] * overlap_count
    if len(weights) != overlap_count:
        raise ValueError("weights length must match proposition accordances length")

    effective_sample_size = sum(max(0.0, weight) for weight in weights)
    if effective_sample_size <= 0:
        return SimilarityScore(
            raw_score=0.0,
            smoothed_score=clamp_score(global_mean),
            overlap_count=overlap_count,
            effective_sample_size=0.0,
            wilson_lower=0.0,
            confidence=ConfidenceLevel.LOW,
        )

    observed_sum = sum(
        clamp_score(value) * max(0.0, weight)
        for value, weight in zip(proposition_accordances, weights, strict=True)
    )
    raw_score = clamp_score(observed_sum / effective_sample_size)
    wilson = wilson_lower_bound(raw_score, effective_sample_size)
    return SimilarityScore(
        raw_score=raw_score,
        smoothed_score=bayesian_smoothed_similarity(
            observed_sum=observed_sum,
            effective_sample_size=effective_sample_size,
            global_mean=global_mean,
            prior_strength=prior_strength,
        ),
        overlap_count=overlap_count,
        effective_sample_size=effective_sample_size,
        wilson_lower=wilson,
        confidence=confidence_level(raw_score, effective_sample_size),
    )
