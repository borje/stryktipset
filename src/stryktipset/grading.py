"""Rättning av rader mot resultat (slutligt eller live)."""

from __future__ import annotations

from typing import Sequence

SIGNS = ("1", "X", "2")


def parse_rows_file(text: str) -> list[str]:
    """Läs rader från en fil i Externa systemspel-format (E,1,X,2,...)."""
    rows = []
    for line in text.splitlines():
        parts = [p.strip().upper() for p in line.strip().split(",")]
        if len(parts) == 14 and parts[0] == "E" and all(p in SIGNS for p in parts[1:]):
            rows.append("".join(parts[1:]))
    return rows


def grade(rows: Sequence[str], outcomes: Sequence[str | None], payouts: Sequence[dict] = ()) -> dict:
    """Antal rätt per rad bland avgjorda/pågående matcher, och vinst om utdelning finns."""
    decided = [j for j, o in enumerate(outcomes) if o]
    hist = [0] * 14
    correct_per_row = []
    for r in rows:
        c = sum(1 for j in decided if r[j] == outcomes[j])
        correct_per_row.append(c)
        hist[c] += 1
    sign_counts = [[sum(1 for r in rows if r[j] == s) for s in SIGNS] for j in range(13)]
    amount = {p["correct"]: p["amount"] for p in payouts}
    wins = [
        {"correct": k, "rows": hist[k], "amount": amount.get(k, 0.0), "total": hist[k] * amount.get(k, 0.0)}
        for k in (13, 12, 11, 10)
    ]
    return {
        "decided": len(decided),
        "histogram": hist,
        "best": max(correct_per_row, default=0),
        "correctPerRow": correct_per_row,
        "signCounts": sign_counts,
        "wins": wins,
        "winnings": sum(w["total"] for w in wins),
        "stake": len(rows),
    }
