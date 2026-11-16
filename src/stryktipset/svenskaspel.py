"""Hämtar veckans Stryktipsomgång från Svenska Spels (inofficiella) JSON-API.

Samma API som spela.svenskaspel.se själv använder; ingen nyckel krävs men
fälten kan ändras utan förvarning.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

BASE_URL = "https://api.spela.svenskaspel.se/draw/1/stryktipset"
SIGNS = ("1", "X", "2")
_KEYS = ("one", "x", "two")


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def _triple(obj: dict | None) -> list[float] | None:
    if not obj:
        return None
    values = [_num(obj.get(k)) for k in _KEYS]
    if any(v is None for v in values):
        return None
    return values  # type: ignore[return-value]


def odds_to_probs(odds: list[float] | None) -> list[float] | None:
    """Decimalodds -> sannolikheter med bookmakerns marginal bortnormaliserad."""
    if not odds or any(o <= 1.0 for o in odds):
        return None
    inv = [1.0 / o for o in odds]
    total = sum(inv)
    return [v / total for v in inv]


def parse_draw(draw: dict) -> dict:
    matches = []
    folket_date = None
    for ev in sorted(draw.get("drawEvents", []), key=lambda e: e["eventNumber"]):
        match = ev.get("match") or {}
        teams = {p.get("type"): p.get("name") for p in match.get("participants", [])}
        home, away = teams.get("home"), teams.get("away")
        if not (home and away):
            home, _, away = (ev.get("eventDescription") or " - ").partition(" - ")
        odds = _triple(ev.get("odds")) or _triple(ev.get("startOdds"))
        folket = _triple(ev.get("svenskaFolket"))
        tips = _triple(ev.get("tioTidningarsTips"))
        folket_date = folket_date or (ev.get("svenskaFolket") or {}).get("date")
        matches.append(
            {
                "nr": ev["eventNumber"],
                "home": home.strip(),
                "away": away.strip(),
                "league": (match.get("league") or {}).get("name"),
                "start": match.get("matchStart"),
                "cancelled": bool(ev.get("cancelled")),
                "odds": odds,
                "oddsProbs": odds_to_probs(odds),
                "folket": [v / 100 for v in folket] if folket else None,
                "tips": [int(v) for v in tips] if tips else None,
            }
        )
    return {
        "drawNumber": draw.get("drawNumber"),
        "comment": draw.get("drawComment"),
        "closeTime": draw.get("regCloseTime"),
        "state": draw.get("drawState"),
        "folketDate": folket_date,
        "netSale": _num(draw.get("currentNetSale")),
        "matches": matches,
    }


def _fetch_current_draw(client: httpx.Client | None = None) -> dict:
    """Returnerar den öppna Stryktipsomgången, eller kastar LookupError."""
    own = client is None
    client = client or httpx.Client(timeout=15, headers={"User-Agent": "stryktipset-radgenerator"})
    try:
        resp = client.get(f"{BASE_URL}/draws")
        resp.raise_for_status()
        draws = resp.json().get("draws") or []
    finally:
        if own:
            client.close()
    if not draws:
        raise LookupError("Ingen öppen Stryktipsomgång just nu (stängt mellan lördag 16 och måndag).")
    return parse_draw(draws[0])


def _sign(home: Any, away: Any) -> str | None:
    try:
        h, a = int(home), int(away)
    except (TypeError, ValueError):
        return None
    return "1" if h > a else "2" if a > h else "X"


def parse_result(result: dict) -> dict:
    """Avgjord omgång från /draws/{nr}/result."""
    events = []
    for ev in sorted(result.get("events", []), key=lambda e: e["eventNumber"]):
        score = ev.get("outcomeScore") or {}
        events.append(
            {
                "nr": ev["eventNumber"],
                "match": ev.get("eventDescription"),
                "outcome": (ev.get("outcome") or "").upper() or None,
                "score": f"{score['home']}–{score['away']}" if "home" in score else None,
                "status": "Inställd" if ev.get("cancelled") else "Slut",
            }
        )
    payouts = []
    for d in result.get("distribution", []):
        name = d.get("name", "")
        correct = int(name.split()[0]) if name[:2].isdigit() else 13 - int(d.get("winDiv", 0))
        payouts.append({"correct": correct, "amount": _num(d.get("amount")) or 0.0, "winners": d.get("winners")})
    return {"drawNumber": result.get("drawNumber"), "final": True, "events": events, "payouts": payouts}


def parse_live(draw: dict) -> dict:
    """Pågående omgång: tecken enligt aktuell ställning i varje match."""
    events = []
    for ev in sorted(draw.get("drawEvents", []), key=lambda e: e["eventNumber"]):
        match = ev.get("match") or {}
        results = {r.get("sportEventResultType"): r for r in match.get("result") or []}
        cur = results.get("Fulltime") or results.get("Current")
        started = match.get("sportEventStatus") not in (None, "NotStarted") and cur is not None
        events.append(
            {
                "nr": ev["eventNumber"],
                "match": ev.get("eventDescription"),
                "outcome": _sign(cur.get("home"), cur.get("away")) if started else None,
                "score": f"{cur['home']}–{cur['away']}" if started else None,
                "status": match.get("status") or ("Inställd" if ev.get("cancelled") else "Ej startad"),
            }
        )
    return {"drawNumber": draw.get("drawNumber"), "final": False, "events": events, "payouts": []}


def _fetch_result(draw_number: int, client: httpx.Client | None = None) -> dict:
    """Slutresultat med utdelning om omgången är avgjord, annars aktuell ställning."""
    own = client is None
    client = client or httpx.Client(timeout=15, headers={"User-Agent": "stryktipset-radgenerator"})
    try:
        resp = client.get(f"{BASE_URL}/draws/{draw_number}/result")
        if resp.status_code == 200 and resp.json().get("result"):
            return parse_result(resp.json()["result"])
        resp = client.get(f"{BASE_URL}/draws/{draw_number}")
        if resp.status_code == 404:
            raise LookupError(f"Omgång {draw_number} finns inte.")
        resp.raise_for_status()
        return parse_live(resp.json()["draw"])
    finally:
        if own:
            client.close()


# ---------- cache ----------
# Alla användare delar samma cache, så Svenska Spel får högst ett anrop per nyckel och TTL.
DRAW_TTL = 300  # öppen omgång: odds och streck ändras långsamt
LIVE_TTL = 60  # pågående omgång: samma takt som sidans autouppdatering
FINAL_TTL = 24 * 3600  # avgjord omgång ändras inte
MAX_ENTRIES = 256

_cache: dict[tuple, tuple[float, dict]] = {}  # nyckel -> (går ut, värde)
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


def _cached(key: tuple, fetch: Callable[[], dict], ttl: Callable[[dict], float]) -> dict:
    """Returnerar cachat värde om det är färskt, annars hämtas nytt.

    Bara en tråd per nyckel hämtar åt gången. Misslyckas hämtningen med ett
    nätverks-/HTTP-fel används det senaste (inaktuella) värdet om det finns.
    """
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        try:
            value = fetch()
        except httpx.HTTPError:
            if hit:
                return hit[1]
            raise
        with _guard:
            if key not in _cache and len(_cache) >= MAX_ENTRIES:
                oldest = min(_cache, key=lambda k: _cache[k][0])
                del _cache[oldest]
                _locks.pop(oldest, None)
            _cache[key] = (time.monotonic() + ttl(value), value)
        return value


def clear_cache() -> None:
    with _guard:
        _cache.clear()
        _locks.clear()


def fetch_current_draw() -> dict:
    """Den öppna Stryktipsomgången (cachad), eller LookupError."""
    return _cached(("draw",), lambda: _fetch_current_draw(), lambda _: DRAW_TTL)


def fetch_result(draw_number: int) -> dict:
    """Slutresultat eller aktuell ställning för en omgång (cachad)."""
    return _cached(
        ("result", draw_number),
        lambda: _fetch_result(draw_number),
        lambda v: FINAL_TTL if v.get("final") else LIVE_TTL,
    )
