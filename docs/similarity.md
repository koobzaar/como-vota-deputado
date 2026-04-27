# Similarity Algorithm Contract

This document is the similarity implementation contract. The current default ranking is
theme-weighted: user votes remain proposition-level, but issue salience comes from curated
theme weights.

## Inputs

For a user `U` and legislator `L`, consider only propositions where the user has an active explicit preference:

- User preference: `u_i in {+1, -1}`.
- Legislator vote: `l_i in {+1, -1, 0, absence}`.
- Session participation rate: `P(i) in [0, 1]`.
- Effective theme weight: `w_i in {0.5, 1.0, 2.0}`.

Inactive soft-deleted user votes remain stored in the database for auditability, but they must never contribute to similarity inputs or outputs.

## Piecewise Accordance

Each user-legislator pair is mapped to `A_i in [0, 1]`.

```text
same position:        A_i = 1.0
opposite position:    A_i = 0.0
formal abstention:    A_i = 0.5
absence:              A_i = 0.5 * (1 - P(i)^2)
```

Abstention is a formal parliamentary action and remains neutral. Absence is treated as Missing Not At Random, with a stronger penalty when participation is high.

## Proposition Aggregation

Users vote at proposition level, but the Câmara may record multiple nominal voting sessions for
the same proposition. Phase 2 computes session-level accordance first and then averages those
session scores into one proposition-level accordance. Each proposition therefore contributes one
unit to `n`.

## Raw Similarity

Phase 2 starts unweighted:

```text
S_raw = sum(A_i) / n
```

The current implementation uses topologically invariant theme weights:

```text
S_weighted = sum(w_i * A_i) / sum(w_i)
```

Scaling every weight by the same positive constant does not change the score:

```text
sum(lambda * w_i * A_i) / sum(lambda * w_i) = sum(w_i * A_i) / sum(w_i)
```

## Ranking Score

Ranking uses Bayesian-smoothed similarity, not Wilson lower bound:

```text
S_final = (observed_sum + alpha * global_mean) / (effective_sample_size + alpha)
```

Defaults:

- `global_mean = 0.48`
- `alpha` in `[3, 5]`, defaulting to `4.0`

For theme-weighted ranking, `observed_sum = sum(w_i * A_i)` and
`effective_sample_size = sum(w_i)`.

The effective proposition weight is resolved from curated themes:

- One active theme: use the user's weight for that theme.
- Multiple active themes: use the arithmetic mean of those theme weights.
- Missing user theme weight: default to `1.0`.
- Unthemed proposition: default to `1.0`.
- Legacy per-proposition user vote weights remain stored for backward compatibility but are not used by the default ranking.

The API still returns `overlap_count` as the number of propositions. It also returns
`effective_sample_size`, the sum of proposition weights used by Bayesian smoothing and Wilson
confidence.

## Wilson Confidence

Wilson lower bound is UI confidence metadata only. It must not be the ranking key.

For `p = S_raw`, `n = effective_sample_size`, and `z = 1.96`:

```text
wilson_lower =
  (p + z^2/(2n) - z * sqrt((p(1-p)/n) + z^2/(4n^2)))
  / (1 + z^2/n)
```

The frontend may map Wilson-derived confidence to `LOW`, `MEDIUM`, or `HIGH` badges.
