"""Reducerade system med garanti.

Spikar och garderingar (tillåtna tecken per match) ger ett fullt system. Vi väljer
en delmängd rader så att varje utfall i det fulla systemet ligger inom
13 - garanti tecken från någon vald rad: om alla resultat ligger inom dina
garderingar har minst en rad minst `garanti` rätt.

Algoritm: girig mängdtäckning (lazy greedy) där raden som täcker flest otäckta
utfall väljs, med högst modellsannolikhet som utslagsfråga. Därefter tas rader
bort som visat sig överflödiga.
"""

from __future__ import annotations

import heapq
import itertools
import math
from typing import Sequence

SIGNS = ("1", "X", "2")
NUM_MATCHES = 13
# Gräns för arbetsmängd (systemstorlek × grannskapsstorlek) så att svaret kommer inom några sekunder.
MAX_WORK = 4_000_000


class SystemTooLarge(ValueError):
    pass


def _structure(allowed: Sequence[str]):
    signs = [[s for s in SIGNS if s in (a or "1X2")] for a in allowed]
    radix = [len(s) for s in signs]
    weights = [1] * NUM_MATCHES
    for j in range(NUM_MATCHES - 2, -1, -1):
        weights[j] = weights[j + 1] * radix[j + 1]
    return signs, radix, weights


def neighbourhood_size(radix: Sequence[int], radius: int) -> int:
    free = [r - 1 for r in radix if r > 1]
    return sum(
        math.prod(combo) for k in range(radius + 1) for combo in itertools.combinations(free, k)
    )


def system_size(allowed: Sequence[str]) -> int:
    return math.prod(len([s for s in SIGNS if s in (a or "1X2")]) for a in allowed)


def reduce_system(
    allowed: Sequence[str],
    guarantee: int,
    probs: Sequence[Sequence[float]] | None = None,
) -> list[str]:
    """Rader som ger `guarantee` rätt om utfallet ligger inom `allowed`."""
    if len(allowed) != NUM_MATCHES:
        raise ValueError("Stryktipset har 13 matcher")
    if not 10 <= guarantee <= 13:
        raise ValueError("Garantin måste vara 10–13 rätt")
    signs, radix, weights = _structure(allowed)
    size = math.prod(radix)
    radius = NUM_MATCHES - guarantee

    def decode(idx: int) -> list[int]:
        return [(idx // w) % r for w, r in zip(weights, radix)]

    def to_row(idx: int) -> str:
        return "".join(signs[j][d] for j, d in enumerate(decode(idx)))

    if radius == 0:
        return [to_row(i) for i in range(size)]

    nb = neighbourhood_size(radix, radius)
    if size * nb > MAX_WORK:
        raise SystemTooLarge(
            f"Systemet är för stort att reducera ({size:,} rader med garanti {guarantee}). ".replace(",", " ")
            + "Spika fler matcher, ta bort garderingar eller höj garantin."
        )

    free = [j for j in range(NUM_MATCHES) if radix[j] > 1]
    # Alla sätt att ändra 1..radius garderade matcher, som (match, steg)-par.
    # Steget s ∈ 1..radix-1 betyder ny siffra = (d + s) % radix.
    changes = [
        list(zip(pos, steps))
        for k in range(1, radius + 1)
        for pos in itertools.combinations(free, k)
        for steps in itertools.product(*(range(1, radix[j]) for j in pos))
    ]

    def neighbours(idx: int):
        d = decode(idx)
        yield idx
        for change in changes:
            n = idx
            for j, s in change:
                n += (((d[j] + s) % radix[j]) - d[j]) * weights[j]
            yield n

    if probs is not None:
        logp = [[math.log(max(probs[j][SIGNS.index(s)], 1e-12)) for s in signs[j]] for j in range(NUM_MATCHES)]

        def score(idx: int) -> float:
            return sum(logp[j][dj] for j, dj in enumerate(decode(idx)))
    else:
        def score(idx: int) -> float:
            return 0.0

    covered = bytearray(size)
    remaining = size
    heap = [(-nb, -score(i), i) for i in range(size)]
    heapq.heapify(heap)
    chosen: list[int] = []
    while remaining and heap:
        neg_gain, neg_score, idx = heapq.heappop(heap)
        gain = sum(1 for n in neighbours(idx) if not covered[n])
        if gain == 0:
            continue
        if gain < -neg_gain:  # inaktuell uppskattning: lägg tillbaka med rätt värde
            heapq.heappush(heap, (-gain, neg_score, idx))
            continue
        chosen.append(idx)
        for n in neighbours(idx):
            if not covered[n]:
                covered[n] = 1
                remaining -= 1

    # Ta bort överflödiga rader (allt de täcker täcks även av andra).
    cover_count = [0] * size
    for idx in chosen:
        for n in neighbours(idx):
            cover_count[n] += 1
    kept = []
    for idx in reversed(chosen):
        if all(cover_count[n] >= 2 for n in neighbours(idx)):
            for n in neighbours(idx):
                cover_count[n] -= 1
        else:
            kept.append(idx)
    kept.reverse()
    return [to_row(i) for i in kept]


def hamming_ok(rows: Sequence[str], allowed: Sequence[str], guarantee: int) -> bool:
    """Kontroll (för tester): varje utfall i fulla systemet har en rad med ≥ guarantee rätt."""
    signs = [[s for s in SIGNS if s in (a or "1X2")] for a in allowed]
    for outcome in itertools.product(*signs):
        if not any(sum(a == b for a, b in zip(outcome, r)) >= guarantee for r in rows):
            return False
    return True
