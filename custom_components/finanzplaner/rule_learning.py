"""Local similarity model for ranking rules and finding comparable bookings."""

from __future__ import annotations

from collections import defaultdict
from math import exp, tanh
from random import Random


def _amount_ratio(left, right):
    a, b = left.fields["amount"], right.fields["amount"]
    return float(min(a, b) / max(a, b))


class NeighbourIndex:
    """Bound comparison work per term, even for long histories on one account."""

    def __init__(self, history, model):
        self.model = model
        self.by_term = defaultdict(list)
        for index, row in enumerate(history):  # newest first
            for term in row.terms:
                entries = self.by_term[term]
                if len(entries) < 64:
                    entries.append((index, row))

    def nearest(self, query):
        # A repeated token is evidence once, regardless of how often it occurs.
        candidates = dict(pair for term in query.terms for pair in self.by_term.get(term, ()))
        ranked = []
        for index, row in candidates.items():
            overlap = 2 * len(query.terms & row.terms) / (len(query.terms) + len(row.terms))
            if overlap < 0.25:
                continue
            # Text dominates. Before training is possible, compare amount ratios.
            similarity = self.model.score(query, row) if self.model else _amount_ratio(query, row)
            ranked.append((2 * overlap + similarity, -index, row))
        ranked.sort(reverse=True)
        if not ranked:
            return []
        cutoff = 0.75 * ranked[0][0]
        return [row for score, _, row in ranked[:12] if score >= cutoff]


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
        _amount_ratio(left, right),
        1.0,  # bias
    )


def _dot(weights, values):
    return sum(w * x for w, x in zip(weights, values, strict=True))


class SimilarityModel:
    """Five tanh units and a sigmoid trained on equal/different verified splits."""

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
