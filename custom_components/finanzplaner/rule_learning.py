"""Small, deterministic similarity model for ranking locally verified rules."""

from __future__ import annotations

from math import exp, tanh
from random import Random


def features(left, right):
    """Pair features exclude names, identifiers and absolute payment amounts."""
    a, b = left.fields, right.fields
    merchant = a["counterparty"] or ""
    other = b["counterparty"] or ""
    words = left.words | right.words
    return (
        float(bool(merchant) and merchant.casefold() == other.casefold()),
        len(left.words & right.words) / max(len(words), 1),
        float(a["account_id"] == b["account_id"]),
        float(a["direction"] == b["direction"]),
        float(min(a["amount"], b["amount"]) / max(a["amount"], b["amount"])),
        1.0,  # bias
    )


def _dot(weights, values):
    return sum(w * x for w, x in zip(weights, values, strict=True))


class SimilarityModel:
    """Five tanh units and a sigmoid trained on equal/different manual splits."""

    def __init__(self, rng):
        self.hidden = [[rng.uniform(-0.5, 0.5) for _ in range(6)] for _ in range(5)]
        self.output = [rng.uniform(-0.5, 0.5) for _ in range(6)]

    def _forward(self, inputs):
        hidden = [tanh(_dot(weights, inputs)) for weights in self.hidden] + [1.0]
        return hidden, 1 / (1 + exp(-_dot(self.output, hidden)))

    def score(self, left, right):
        return self._forward(features(left, right))[1]

    def _train(self, inputs, target):
        hidden, prediction = self._forward(inputs)
        step = 0.08 * (target - prediction)
        for i, weights in enumerate(self.hidden):
            gradient = step * self.output[i] * (1 - hidden[i] ** 2)
            for j, value in enumerate(inputs):
                weights[j] += gradient * value
        for i, value in enumerate(hidden):
            self.output[i] += step * value

    @classmethod
    def fit(cls, rows):
        """Bound CPU work and avoid learning a constant from one allocation class."""
        groups = {}
        for row in rows:
            if row.split:
                groups.setdefault(row.split, []).append(row)
        labels = list(groups)
        repeated = [key for key in labels if len(groups[key]) >= 2]
        if len(labels) < 2 or not repeated or len(rows) < 8:
            return None
        rng = Random(42)
        model = cls(rng)
        pairs = []
        for _ in range(min(160, len(rows) * 2)):
            positive = rng.sample(groups[rng.choice(repeated)], 2)
            negative = [rng.choice(groups[key]) for key in rng.sample(labels, 2)]
            pairs.extend([(features(*positive), 1), (features(*negative), 0)])
        for _ in range(10):
            rng.shuffle(pairs)
            for inputs, target in pairs:
                model._train(inputs, target)
        return model
