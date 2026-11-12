"""Embedding preparation shared by the simulator and trainer."""

from __future__ import annotations

import numpy as np


def normalize_rows(values: np.ndarray) -> np.ndarray:
    """Normalize each row to unit length."""
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.maximum(norms, 1e-12)


def center_and_normalize(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remove the catalog anisotropy baseline, then normalize each row."""
    matrix = np.asarray(values, dtype=np.float32)
    center = matrix.mean(axis=0)
    return normalize_rows(matrix - center), center
