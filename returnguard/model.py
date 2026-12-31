"""Logistic regression from scratch: small, fast, calibrated enough to price decisions, and explainable.

Each score breaks down into per-feature contributions against the average training order, so every flag comes
with the three facts that pushed it up. No hidden layers to defend in front of a customer or a regulator.
"""
from __future__ import annotations

import math
import random

from .features import BLIND, NUMERIC


def sig(z: float) -> float:
    if z < -35:
        return 0.0
    return 1 / (1 + math.exp(-z))


class Model:
    def __init__(self, blind: bool = False):
        self.blind = blind
        self.names: list[str] = []
        self.w: list[float] = []
        self.b = 0.0
        self.mean: dict[str, float] = {}
        self.std: dict[str, float] = {}
        self.base: dict[str, float] = {}

    def _x(self, f: dict) -> list[tuple[int, float]]:
        row = []
        for i, n in enumerate(self.names):
            v = f[n]
            if n in self.std:
                v = max(-4.0, min(4.0, (v - self.mean[n]) / self.std[n]))  # no wild extrapolation
            if v:
                row.append((i, v))
        return row

    def fit(self, feats: list[dict], y: list[int], epochs: int = 6, l2: float = 3e-4, seed: int = 0) -> "Model":
        self.names = [n for n in feats[0] if not (self.blind and n in BLIND)]
        for n in self.names:
            col = [f[n] for f in feats]
            m = sum(col) / len(col)
            if n in NUMERIC:
                s = math.sqrt(sum((v - m) ** 2 for v in col) / len(col)) or 1.0
                self.mean[n], self.std[n] = m, s
                self.base[n] = 0.0
            else:
                self.base[n] = m
        X = [self._x(f) for f in feats]
        k = len(self.names)
        w, mw, vw = [0.0] * k, [0.0] * k, [0.0] * k
        prior = sum(y) / len(y)
        b, mb, vb = math.log(prior / (1 - prior)), 0.0, 0.0
        rng = random.Random(seed)
        idx = list(range(len(X)))
        lr, b1, b2, eps, t = 0.02, 0.9, 0.999, 1e-8, 0
        for _ in range(epochs):
            rng.shuffle(idx)
            for j in idx:
                row = X[j]
                z = b
                for i, v in row:
                    z += w[i] * v
                g = sig(z) - y[j]
                t += 1
                c1, c2 = 1 - b1 ** t, 1 - b2 ** t
                mb = b1 * mb + (1 - b1) * g
                vb = b2 * vb + (1 - b2) * g * g
                b -= lr * (mb / c1) / (math.sqrt(vb / c2) + eps)
                for i, v in row:
                    gi = g * v + l2 * w[i]
                    mw[i] = b1 * mw[i] + (1 - b1) * gi
                    vw[i] = b2 * vw[i] + (1 - b2) * gi * gi
                    w[i] -= lr * (mw[i] / c1) / (math.sqrt(vw[i] / c2) + eps)
        self.w, self.b = w, b
        return self

    def prob(self, f: dict) -> float:
        z = self.b
        for i, v in self._x(f):
            z += self.w[i] * v
        return sig(z)

    def contributions(self, f: dict) -> list[tuple[str, float]]:
        """Each feature's push on the log-odds against the average training order, kept only when it describes
        something true of this order: a yes/no feature that is present, or a number above the average.
        So a reason never says "beauty" about an electronics order."""
        out = []
        for i, n in enumerate(self.names):
            v = f[n]
            if n in self.std:
                v = max(-4.0, min(4.0, (v - self.mean[n]) / self.std[n]))
                present = v > 0.25
            else:
                present = v > 0
            c = self.w[i] * (v - self.base[n])
            if present and abs(c) > 0.12:
                out.append((n, c))
        return sorted(out, key=lambda t: -t[1])

    def weights(self) -> list[tuple[str, float]]:
        return sorted(zip(self.names, self.w), key=lambda t: -abs(t[1]))
