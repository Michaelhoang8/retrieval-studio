"""Finite-difference check of the training gradient and disabled feature contract."""

from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.train_ranker import fit, objective


def main():
    random = np.random.default_rng(723)
    pairs = random.normal(size=(41, 8))
    weights = random.normal(size=8) / 3
    loss, gradient = objective(weights, pairs, 0.1)
    independent_loss = sum(
        np.logaddexp(0, -sum(a * b for a, b in zip(row, weights))) for row in pairs
    ) / len(pairs) + 0.05 * sum(weights**2)
    assert abs(loss - independent_loss) < 1e-12
    differences = []
    for i in range(8):
        delta = np.zeros(8)
        delta[i] = 1e-6
        numerical = (
            objective(weights + delta, pairs, 0.1)[0]
            - objective(weights - delta, pairs, 0.1)[0]
        ) / 2e-6
        differences.append(abs(numerical - gradient[i]))
    assert max(differences) < 1e-8
    features = random.normal(size=(90, 8))
    fitted = fit(features, pairs, 0.1, [0, 1, 2, 3, 4, 7])
    assert fitted["weights"][5] == fitted["weights"][6] == 0
    assert fitted["maximum_gradient"] < 1e-6
    print(
        f"Gradient finite-difference error {max(differences):.3g}; positional ablation exact zero; convergence passed"
    )


if __name__ == "__main__":
    main()
