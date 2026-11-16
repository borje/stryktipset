"""Sannolikhetsmodell och radgenerering för Stryktipset."""

from __future__ import annotations

import heapq
import math
import random
from typing import Literal, Sequence

SIGNS = ("1", "X", "2")
MAX_ROWS = 10_000  # Svenska Spels gräns för egna rader per fil
Mode = Literal["slump", "sannolik"]


def tips_to_probs(tips: Sequence[int], smoothing: float = 0.5) -> list[float]:
    """Antal tidningar per tecken (summa 10) -> sannolikheter.

    Lite utjämning så att ett tecken ingen tidning tippar inte blir omöjligt.
    """
    smoothed = [max(0, t) + smoothing for t in tips]
    total = sum(smoothed)
    return [v / total for v in smoothed]


def _normalize(p: Sequence[float]) -> list[float]:
    total = sum(p)
    return [v / total for v in p] if total > 0 else [1 / 3] * 3


def blend(
    odds_probs: Sequence[float] | None,
    tips: Sequence[int] | None,
    folket: Sequence[float] | None = None,
    weights: tuple[float, float, float] = (1.0, 0.0, 0.0),
) -> list[float]:
    """Vägd mix av odds, tio tidningars tips och svenska folkets streck.

    weights = (odds, tidningar, folket), normaliseras över de källor som finns
    för matchen. Saknas alla viktade källor används första tillgängliga i
    ordningen odds, tidningar, folket; saknas allt blir det 1/3 per tecken.
    """
    sources = [
        list(odds_probs) if odds_probs else None,
        tips_to_probs(tips) if tips and sum(tips) > 0 else None,
        _normalize(folket) if folket and sum(folket) > 0 else None,
    ]
    used = [(max(0.0, w), s) for w, s in zip(weights, sources) if s is not None and w > 0]
    total = sum(w for w, _ in used)
    if total > 0:
        return [sum(w * s[i] for w, s in used) / total for i in range(3)]
    fallback = next((s for s in sources if s is not None), None)
    return fallback or [1 / 3] * 3


def value_tilt(probs: Sequence[float], folket: Sequence[float] | None, strength: float) -> list[float]:
    """Förskjut sannolikheterna mot tecken som är understreckade av svenska folket.

    p' ∝ p · (p / streck)^strength. strength = 0 lämnar p orört; högre värde
    ger fler tecken där modellen tror mer än folket (bättre utdelning om de går in).
    """
    if not folket or strength <= 0 or sum(folket) <= 0:
        return list(probs)
    f = _normalize(folket)
    return _normalize([p * (p / max(fi, 0.01)) ** strength for p, fi in zip(probs, f)])


def restrict(probs: Sequence[float], allowed: str | None) -> list[float]:
    """Nollställ uteslutna tecken och normalisera om. allowed t.ex. "1X"; None/"" = alla."""
    if not allowed:
        return list(probs)
    masked = [p if s in allowed else 0.0 for s, p in zip(SIGNS, probs)]
    if sum(masked) <= 0:  # alla tillåtna tecken hade sannolikhet 0
        masked = [1.0 if s in allowed else 0.0 for s in SIGNS]
    return _normalize(masked)


def possible_rows(probs: Sequence[Sequence[float]]) -> int:
    return math.prod(sum(1 for v in p if v > 0) for p in probs)


def row_probability(row: str, probs: Sequence[Sequence[float]]) -> float:
    return math.prod(p[SIGNS.index(s)] for s, p in zip(row, probs))


def most_probable_rows(probs: Sequence[Sequence[float]], n: int) -> list[str]:
    """De n mest sannolika raderna (bästa-först-sökning över produktrummet)."""
    # bara tecken med sannolikhet > 0 (uteslutna tecken kommer aldrig med)
    order = [sorted((i for i in range(3) if p[i] > 0), key=lambda i: -p[i]) or [0, 1, 2] for p in probs]
    logp = [[math.log(max(p[i], 1e-300)) for i in o] for p, o in zip(probs, order)]

    def score(state: tuple[int, ...]) -> float:
        return sum(lp[k] for lp, k in zip(logp, state))

    start = (0,) * len(probs)
    heap = [(-score(start), start)]
    seen = {start}
    rows: list[str] = []
    while heap and len(rows) < n:
        _, state = heapq.heappop(heap)
        rows.append("".join(SIGNS[o[k]] for o, k in zip(order, state)))
        for i, k in enumerate(state):
            if k < len(order[i]) - 1:
                nxt = state[:i] + (k + 1,) + state[i + 1 :]
                if nxt not in seen:
                    seen.add(nxt)
                    heapq.heappush(heap, (-score(nxt), nxt))
    return rows


def sampled_rows(probs: Sequence[Sequence[float]], n: int, seed: int | None = None) -> list[str]:
    """n unika rader dragna slumpmässigt enligt sannolikheterna."""
    rng = random.Random(seed)
    rows: dict[str, None] = {}
    attempts, limit = 0, n * 200
    while len(rows) < n and attempts < limit:
        attempts += 1
        rows["".join(rng.choices(SIGNS, weights=p)[0] for p in probs)] = None
    if len(rows) < n:  # mycket spikade sannolikheter: fyll på med de mest sannolika
        for row in most_probable_rows(probs, n * 2):
            rows.setdefault(row, None)
            if len(rows) >= n:
                break
    return list(rows)


def generate(
    probs: Sequence[Sequence[float]],
    n: int,
    mode: Mode = "slump",
    seed: int | None = None,
) -> list[str]:
    if len(probs) != 13:
        raise ValueError("Stryktipset har 13 matcher")
    n = max(1, min(int(n), MAX_ROWS, possible_rows(probs)))
    if mode == "sannolik":
        return most_probable_rows(probs, n)
    return sampled_rows(probs, n, seed)


def to_svenskaspel_file(rows: Sequence[str], game: str = "Stryktipset") -> str:
    """Svenska Spels format för Externa systemspel: produktnamn, sedan en E-rad per enkelrad.

    Spec (kopia): github.com/etnt/stryktipset/blob/main/README-external-stryktipset-format.md
    Max 10 000 enkelrader (2 200 för Spela tillsammans), max insats 20 000 kr.
    """
    lines = [game] + ["E," + ",".join(row) for row in rows]
    return "\r\n".join(lines) + "\r\n"
