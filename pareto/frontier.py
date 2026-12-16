"""Robust Pareto frontier computation."""

from __future__ import annotations

import numpy as np


def pareto_mask_margins(prix: np.ndarray, lo: np.ndarray,
                        hi: np.ndarray) -> np.ndarray:
    """A model is dominated only if another model, at least as cheap, has a
    lower margin above its upper margin."""
    n = len(prix)
    mask = np.ones(n, dtype=bool)
    for i in range(n):
        if np.any((prix <= prix[i] + 1e-12) & (lo > hi[i] + 1e-12)):
            mask[i] = False
    return mask


def frontier_indices(x: np.ndarray, y: np.ndarray, lo: np.ndarray,
                     hi: np.ndarray, y_min: float | None = None,
                     envelope: float = 10.0) -> np.ndarray:
    """Return sorted indices on the robust Pareto frontier."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    if len(x) == 0:
        return np.array([], dtype=int)
    front = np.flatnonzero(pareto_mask_margins(x, lo, hi))
    if y_min is not None:
        front = front[y[front] >= y_min]
    if len(front) == 0:
        return front
    front = front[np.lexsort((-y[front], x[front]))]
    env_all = np.maximum.accumulate(y[front])
    front = front[y[front] >= env_all - envelope]
    return front
